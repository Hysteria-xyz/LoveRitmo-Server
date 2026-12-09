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

SIZES = {'original': (1024, 768), '720p': (1280, 720), '1080p': (1920, 1080)}


def load_settings(base):
    try:
        value = json.loads((Path(base)/'data/display.json').read_text(encoding='utf-8'))
        resolution = value.get('resolution', 'original')
    except (OSError, ValueError, AttributeError):
        resolution = 'original'
    return {'resolution': resolution if resolution in SIZES else 'original'}


def save_settings(base, resolution):
    if resolution not in SIZES:
        raise ValueError('Resolución no admitida')
    path = Path(base)/'data/display.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'resolution': resolution}, indent=2), encoding='utf-8')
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
        hwnd=None;deadline=time.monotonic()+40
        while time.monotonic()<deadline and client.alive():
            found=[]
            @client.callback
            def visit(window, unused):
                owner=wintypes.DWORD();user.GetWindowThreadProcessId(window,ctypes.byref(owner))
                rect=wintypes.RECT()
                if owner.value==pid and user.IsWindowVisible(window):
                    user.GetClientRect(window,ctypes.byref(rect))
                    if rect.right>=640 and rect.bottom>=480:found.append(window)
                return True
            user.EnumWindows(visit,0)
            if found:hwnd=found[0];break
            time.sleep(.25)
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
