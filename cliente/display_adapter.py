"""Configuración de resolución y tamaño de ventana del cliente de laboratorio."""
if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import time

# El HUD se coloca respecto al ancho logico (ancho * 768 / alto): sirve para cualquier pantalla
# mas ancha que 4:3, desde 16:10 hasta 21:9.
SIZES = {'original': (1024, 768),
         '720p': (1280, 720), '768p': (1366, 768), '900p': (1600, 900), '1080p': (1920, 1080),
         '1440p': (2560, 1440), '2160p': (3840, 2160),
         '800p-16x10': (1280, 800), '900p-16x10': (1440, 900), '1050p-16x10': (1680, 1050),
         '1200p-16x10': (1920, 1200), '1600p-16x10': (2560, 1600),
         '1080p-21x9': (2560, 1080), '1440p-21x9': (3440, 1440)}
WIDE = tuple(key for key in SIZES if key != 'original')
# El juego no tiene limitador propio y apaga la sincronizacion vertical al crear el dispositivo
# (PresentationInterval = IMMEDIATE): 'libre' es su comportamiento original; 'vsync' lo limita al monitor.
FPS_MODES = ('libre', 'vsync')


def screen_size():
    """Pixeles reales de la pantalla principal (sin el escalado de Windows); None si no se sabe."""
    if os.name != 'nt':
        return None
    try:
        user = ctypes.WinDLL('user32'); gdi = ctypes.WinDLL('gdi32')
        user.GetDC.restype = wintypes.HDC
        user.GetDC.argtypes = [wintypes.HWND]
        user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        gdi.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
        hdc = user.GetDC(None)
        try:
            size = gdi.GetDeviceCaps(hdc, 118), gdi.GetDeviceCaps(hdc, 117)   # DESKTOPHORZRES, DESKTOPVERTRES
        finally:
            user.ReleaseDC(None, hdc)
        return size if all(size) else None
    except (OSError, AttributeError):
        return None


class _DevMode(ctypes.Structure):
    _fields_ = [('name', wintypes.WCHAR * 32), ('spec', wintypes.WORD), ('driver', wintypes.WORD),
                ('size', wintypes.WORD), ('extra', wintypes.WORD), ('fields', wintypes.DWORD),
                ('union', ctypes.c_byte * 16), ('color', ctypes.c_short), ('duplex', ctypes.c_short),
                ('y_resolution', ctypes.c_short), ('tt_option', ctypes.c_short), ('collate', ctypes.c_short),
                ('form', wintypes.WCHAR * 32), ('log_pixels', wintypes.WORD), ('bits', wintypes.DWORD),
                ('width', wintypes.DWORD), ('height', wintypes.DWORD), ('flags', wintypes.DWORD),
                ('frequency', wintypes.DWORD), ('rest', ctypes.c_byte * 32)]


def display_modes():
    """Modos de 32 bits que admite el monitor principal; None si no se sabe."""
    if os.name != 'nt':
        return None
    try:
        enum = ctypes.WinDLL('user32').EnumDisplaySettingsW
        enum.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_DevMode)]
        modes, index, mode = set(), 0, _DevMode()
        mode.size = ctypes.sizeof(_DevMode)
        while index < 4096 and enum(None, index, ctypes.byref(mode)):
            if mode.bits == 32:
                modes.add((mode.width, mode.height))
            index += 1
        return modes or None
    except (OSError, AttributeError):
        return None


def fits_screen(resolution, screen=None, modes=None):
    """La resolucion tiene que caber en la pantalla y ser un modo del monitor: si el juego se pone
    en pantalla completa, Direct3D no puede crear el dispositivo con un tamano que el monitor no admite."""
    width, height = SIZES[resolution]
    screen = screen or screen_size()
    if screen is not None and (width > screen[0] or height > screen[1]):
        return False
    modes = modes if modes is not None else display_modes()
    return modes is None or (width, height) in modes


def load_settings(base):
    try:
        value = json.loads((Path(base)/'data/display.json').read_text(encoding='utf-8'))
        resolution = value.get('resolution', 'original')
        fps = value.get('fps', 'libre')
    except (OSError, ValueError, AttributeError):
        resolution, fps = 'original', 'libre'
    return {'resolution': resolution if resolution in SIZES else 'original', 'fps': fps if fps in FPS_MODES else 'libre'}


def save_settings(base, resolution, fps=None):
    if resolution not in SIZES:
        raise ValueError('Resolución no admitida')
    fps = fps or load_settings(base)['fps']
    if fps not in FPS_MODES:
        raise ValueError('Modo de FPS no admitido')
    path = Path(base)/'data/display.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'resolution': resolution, 'fps': fps}, indent=2), encoding='utf-8')
    os.replace(temporary, path)


def geometry(resolution):
    width,height = SIZES[resolution]
    scale = height/768
    return {'width':width,'height':height,'hud_scale':scale,
            'hud_left':0,'hud_width':width,'logical_width':width/scale}


def apply(pid, client_root, resolution):
    if resolution not in SIZES:
        raise ValueError('Resolución no admitida')
    if os.name != 'nt':
        raise OSError('La resolución del cliente requiere Windows')
    from cliente.client_diagnostics import WindowsClient
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    try:
        user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        user.SetProcessDPIAware()
    user.GetClientRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
    user.GetWindowLongW.argtypes=[wintypes.HWND,ctypes.c_int]
    user.GetWindowLongW.restype=wintypes.LONG
    user.AdjustWindowRectEx.argtypes=[ctypes.POINTER(wintypes.RECT),wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    user.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.UINT]
    user.GetWindowTextW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
    kernel.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
    expected=(Path(client_root)/'LoveRitmo.exe').resolve()
    manifest=json.loads(expected.with_suffix('.lab-patch.json').read_text(encoding='utf-8'))
    if manifest.get('display',{}).get('resolution_key','original') != resolution:
        raise ValueError('Reinicia el juego para aplicar el parche de esta resolución')
    client=WindowsClient(int(pid))
    try:
        name=ctypes.create_unicode_buffer(32768);length=wintypes.DWORD(len(name))
        if not kernel.QueryFullProcessImageNameW(client.handle,0,name,ctypes.byref(length)) or Path(name.value).resolve()!=expected:
            raise ValueError('El proceso no corresponde a la copia del laboratorio')
        hwnd=None;deadline=time.monotonic()+40;candidate=None
        while time.monotonic()<deadline and client.alive():
            found=[]
            @client.callback
            def visit(window, unused):
                owner=wintypes.DWORD();user.GetWindowThreadProcessId(window,ctypes.byref(owner))
                rect=wintypes.RECT()
                if owner.value==pid and user.IsWindowVisible(window):
                    user.GetClientRect(window,ctypes.byref(rect))
                    if rect.right>=640 and rect.bottom>=480:
                        title=ctypes.create_unicode_buffer(256);user.GetWindowTextW(window,title,256)
                        found.append((title.value,window))
                return True
            user.EnumWindows(visit,0)
            # Al arrancar el juego muestra antes una ventana "Please Wait..." sin marco; solo vale la
            # ventana principal ("Love Ritmo"). Si no aparece, se usa la ultima candidata vista.
            main=[window for title,window in found if title=='Love Ritmo']
            if main:hwnd=main[0];break
            if found:candidate=found[0][1]
            time.sleep(.25)
        hwnd=hwnd or (candidate if client.alive() else None)
        if not hwnd:raise RuntimeError('No apareció la ventana del juego')
        if resolution=='original':return dict(pid=pid,resolution=resolution,**geometry(resolution))
        time.sleep(2)
        width,height=SIZES[resolution]
        style=user.GetWindowLongW(hwnd,-16)&0xffffffff
        extended=user.GetWindowLongW(hwnd,-20)&0xffffffff
        rect=wintypes.RECT()
        user.GetClientRect(hwnd,ctypes.byref(rect))
        if (rect.right,rect.bottom)==(width,height) and client.alive():
            return dict(pid=pid,resolution=resolution,client_size=[rect.right,rect.bottom],
                        mode='window' if style&0x00c00000 else 'fullscreen',**geometry(resolution))
        if not style&0x00c00000:
            raise ValueError(f'El juego abrió a {rect.right}x{rect.bottom}; la resolución solicitada es {width}x{height}')
        border=wintypes.RECT(0,0,width,height)
        user.AdjustWindowRectEx(ctypes.byref(border),style,False,extended)
        # Exact framebuffer dimensions; never silently substitute another resolution.
        screen_w,screen_h=user.GetSystemMetrics(0),user.GetSystemMetrics(1)
        outer_w,outer_h=border.right-border.left,border.bottom-border.top
        x=max(0,(screen_w-outer_w)//2);y=max(0,(screen_h-outer_h)//2)
        if not user.SetWindowPos(hwnd,None,x,y,outer_w,outer_h,0x14):
            raise ctypes.WinError(ctypes.get_last_error())
        time.sleep(.5)
        rect=wintypes.RECT();user.GetClientRect(hwnd,ctypes.byref(rect))
        if (rect.right,rect.bottom)!=(width,height) or not client.alive():
            raise RuntimeError(f'El cliente no aceptó {width}x{height}: área {rect.right}x{rect.bottom}, activo={client.alive()}')
        return dict(pid=pid,resolution=resolution,client_size=[rect.right,rect.bottom],**geometry(resolution))
    finally:
        client.kernel.CloseHandle(client.handle)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--client-root',type=Path,required=True)
    args=parser.parse_args();base=Path(__file__).resolve().parents[1]
    report=apply(args.pid,args.client_root,load_settings(base)['resolution'])
    (base/'evidence').mkdir(exist_ok=True)
    (base/'evidence/display-applied.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report))


if __name__=='__main__':main()
