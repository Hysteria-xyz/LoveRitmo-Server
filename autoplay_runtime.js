// Runtime-only adapter for the verified 32-bit laboratory client: Classic-compatible modes and Monster.
'use strict';
const base = Process.getModuleByName('LoveRitmo.exe').base;
const at = address => base.add(address - 0x400000);
function signature(address, expected) {
    const actual = Array.from(new Uint8Array(at(address).readByteArray(expected.length)));
    if (actual.some((b, i) => b !== expected[i])) throw new Error('Cliente incompatible: ' + address.toString(16));
}
if (Process.pointerSize !== 4) throw new Error('Se requiere el cliente de 32 bits');
signature(0x907e80, [0x55,0x8b,0xec,0x51,0x56,0x8b,0xf1,0x8b,0x06]);
signature(0x908452, [0x8b,0xc1,0xd9,0x44,0x24,0x08,0x8b,0x4c,0x24,0x04]);
signature(0x9085b2, [0x6a,0x08,0xb8,0xb1,0x99,0xab,0x00]);
signature(0x908549, [0x56,0x8b,0xf1,0xe8,0x98,0xff,0xff,0xff]);
signature(0x706535, [0x56,0x8b,0xf1,0x8b,0x46,0x10,0x8b,0x4e,0x0c]);
signature(0x9089bc, [0x55,0x8b,0xec,0x83,0xec,0x4c,0x53,0x8b,0xd9]);
// Solo se modifica el argumento VK de los receptores de teclado de gameplay.
let keyBindings = {};
const heldKeys = new Map();
const keyboardHandlers = [
 [0x907dba,0x907ded,[0x80,0xb9,0x4f,0x05,0,0,1,0x75],[0x8b,0x44,0x24,0x0c,0xc6,0x44,0x08,0x41]],
 [0x908f80,0x908fa1,[0x8b,0x44,0x24,0x0c,0x80,0x7c,0x08,0x49],[0x8b,0x44,0x24,0x0c,0xc6,0x44,0x08,0x49]],
 [0x90adfa,0x90ae1b,[0x8b,0x44,0x24,0x0c,0x80,0x7c,0x08,0x4e],[0x8b,0x44,0x24,0x0c,0xc6,0x44,0x08,0x4e]],
 [0x90ec05,0x90ec38,[0x80,0xb9,0x50,0x05,0,0,1,0x75],[0x8b,0x44,0x24,0x0c,0xc6,0x44,0x08,0x42]]
];
for (const [down,up,downSignature,upSignature] of keyboardHandlers) {
 signature(down,downSignature); signature(up,upSignature);
 Interceptor.attach(at(down), {onEnter(args) {
    const source=args[2].toUInt32();
    const key=this.context.ecx.toString()+':'+source;
    const target=heldKeys.has(key) ? heldKeys.get(key) : keyBindings[source];
    if (target !== undefined) { heldKeys.set(key,target); args[2]=ptr(target); }
 }});
 Interceptor.attach(at(up), {onEnter(args) {
    const source=args[2].toUInt32();
    const key=this.context.ecx.toString()+':'+source;
    const target=heldKeys.has(key) ? heldKeys.get(key) : keyBindings[source];
    heldKeys.delete(key);
    if (target !== undefined) args[2]=ptr(target);
 }});
}
const allocate = new NativeFunction(at(0x4011ca), 'pointer', ['pointer','uint','uint'], 'thiscall');
signature(0x90eca5, [0x55,0x8b,0xec,0x51,0x56,0x8b,0xf1,0x8b,0x06]);
signature(0x90f28c, [0x8b,0xc1,0xd9,0x44,0x24,0x08,0x8b,0x4c,0x24,0x04]);
signature(0x90f3ec, [0x6a,0x08,0xb8,0xb1,0x99,0xab,0x00]);
const adapters = [
    {name:'Classic', update:0x907e80, ctor:0x908452, destroy:0x908549, destructor:0x9085b2, offset:0x545, stub:0xb7a848},
    {name:'Monster', update:0x90eca5, ctor:0x90f28c, destroy:0x90f383, destructor:0x90f3ec, offset:0x551, stub:0xb7ad50}
];
for (const adapter of adapters) {
    adapter.construct = new NativeFunction(at(adapter.ctor), 'pointer', ['pointer','pointer','float'], 'thiscall');
    adapter.release = new NativeFunction(at(adapter.destroy), 'pointer', ['pointer','uint'], 'thiscall');
}
const owned = new Map();
let enabled = false, accuracy = 100, stopping = false, lastFrame = 0, notes = 0, actions = 0;
let keyIntervalMs = 60;
const building = new Map();
function remove(controller) {
    const key = controller.toString(), state = owned.get(key);
    if (!state) return;
    // Executed on the game thread, before update or destruction, never from RPC.
    if (!controller.add(state.adapter.offset).readPointer().equals(state.auto)) throw new Error('La interfaz automática cambió');
    controller.add(state.adapter.offset).writePointer(state.original);
    controller.add(state.adapter.offset - 1).writeU8(state.originalFlag);
    owned.delete(key);
    state.adapter.release(state.auto, 1);
}
function fail(error) { enabled = false; send({event:'error', detail:String(error)}); }
for (const adapter of adapters) {
Interceptor.attach(at(adapter.update), {
    onEnter() {
        const controller = this.context.ecx;
        lastFrame = Date.now();
        try {
            const key = controller.toString();
            if (!enabled || stopping) { remove(controller); return; }
            let state = owned.get(key);
            if (!state) {
                const original = controller.add(adapter.offset).readPointer();
                // Only replace the game's empty IKeyNoteAutoPlay implementation.
                if (original.isNull() || !original.readPointer().equals(at(adapter.stub))) return;
                const beat = controller.readPointer().add(0x1e4).readFloat();
                if (!Number.isFinite(beat) || beat <= 0) return;
                const allocation = allocate(at(0xd58d5c), 0x74, 4);
                if (allocation.isNull()) throw new Error('Sin memoria para autoplay');
                const auto = adapter.construct(allocation, controller, beat);
                state = {original, auto, adapter, originalFlag: controller.add(adapter.offset - 1).readU8()};
                auto.add(0x20).writeU32(accuracy);
                owned.set(key, state);
                controller.add(adapter.offset).writePointer(auto);
                controller.add(adapter.offset - 1).writeU8(1);
                send({event:'controller', mode:adapter.name, accuracy});
            }
            state.auto.add(0x20).writeU32(accuracy);
        } catch (error) { fail(error); }
    }
});
Interceptor.attach(at(adapter.destructor), {onEnter() {
    try { remove(this.context.ecx); } catch (error) { fail(error); }
}});
}
// El cliente puede restablecer la interfaz Monster antes de destruir el controlador.
Interceptor.attach(at(0x90ed67), {onEnter() { try { remove(this.context.ecx); } catch (error) { fail(error); } }});
function isOwned(auto) { for (const state of owned.values()) if (state.auto.equals(auto)) return true; return false; }
Interceptor.attach(at(0x9089bc), {
    onEnter() {
        if (!isOwned(this.context.ecx)) return;
        notes++;
        this.batch = {queue: this.context.ecx.add(0xc), records: []};
        building.set(this.threadId, this.batch);
    },
    onLeave() {
        if (!this.batch) return;
        building.delete(this.threadId);
        try {
            const records = this.batch.records;
            const times = sequenceAutoplay(records, keyIntervalMs);
            let staggered = 0;
            records.forEach((record, index) => {
                if (times[index] !== record.time) {
                    record.pointer.add(4).writeFloat(times[index]);
                    staggered++;
                }
            });
            if (staggered) send({event:'sequence', arrows:records.filter(r=>r.kind<8).length, staggered, key_interval_ms:keyIntervalMs});
        } catch (error) { fail(error); }
    }
});
Interceptor.attach(at(0x706535), {onEnter(args) {
    const batch = building.get(this.threadId);
    if (!batch || !this.context.ecx.equals(batch.queue)) return;
    try {
        const pointer = args[0].readPointer();
        batch.records.push({pointer, kind:pointer.readU32(), time:pointer.add(4).readFloat()});
    } catch (error) { fail(error); }
}});
// Actual native key/space dispatches (not fabricated judgement packets).
for (const address of [0x9082f0, 0x908382, 0x90f0c8, 0x90f116]) Interceptor.attach(at(address), {
    onEnter() { if (owned.has(this.context.ecx.toString())) actions++; }
});
function status() { return {enabled, accuracy, key_interval_ms:keyIntervalMs, controllers:owned.size, playing:Date.now()-lastFrame < 1500, notes, actions}; }
rpc.exports = {
    configure(value) {
        if (value.key_bindings) keyBindings = value.key_bindings;
        accuracy = Math.max(1, Math.min(100, Math.round(Number(value.accuracy) || 100)));
        keyIntervalMs = Math.max(20, Math.min(200, Math.round(Number(value.key_interval_ms) || 60)));
        enabled = !stopping && value.enabled === true;
        return status();
    },
    status,
    stop() { stopping = true; enabled = false; return status(); }
};
send({event:'ready', modes:['Classic', 'Monster']});
