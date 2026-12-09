"""Scoped world-to-HUD conversion; never alter scene/portrait camera matrices."""
import struct


def world_overlay_code(address, logical_width_address, logical_height_address):
    # Import only on invocation: the installer may import this helper itself.
    from cliente.hud_wide_patch import X86
    code = X86(address)
    code.emit('55 8bec 56 57 8b7508 8bf9 ff750c 56')
    code.jump('e8', 0x998e20)  # thiscall(out, world), ret 8
    code.emit('9c 50 85c0')
    code.jump('0f84', 'done')
    # Positive viewport dimensions only. Output Z and return status stay intact.
    for field in (0x270, 0x274):
        code.emit('83bf'); code.emit(struct.pack('<I', field)); code.emit('00')
        code.jump('0f8e', 'done')
    for component, origin, dimension, target in (
            (0, 0x278, 0x270, logical_width_address),
            (4, 0x27c, 0x274, logical_height_address)):
        code.emit(bytes((0xd9, 0x46, component)))  # fld output coordinate
        code.emit('d8a7'); code.emit(struct.pack('<I', origin))
        code.emit('d80d'); code.emit(struct.pack('<I', target))
        code.emit('d8b7'); code.emit(struct.pack('<I', dimension))
        code.emit(bytes((0xd9, 0x5e, component)))
    code.label('done')
    code.emit('58 9d 5f 5e 5d c20800')
    return code.finish()
