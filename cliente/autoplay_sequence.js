'use strict';

// Times use the song clock, not wall-clock timers. SPACE (kind 8) is immutable.
function sequenceAutoplay(records, intervalMs) {
    const times = records.map(record => record.time);
    const interval = Math.max(20, Math.min(200, intervalMs)) / 1000;
    for (let begin = 0; begin < records.length;) {
        let end = begin + 1;
        const first = records[begin];
        if (first.kind >= 8 || !Number.isFinite(first.time)) { begin = end; continue; }
        while (end < records.length && records[end].kind < 8 && records[end].time === first.time) end++;
        const count = end - begin;
        if (count > 1) {
            const deadline = records.slice(end).reduce((limit, record) =>
                Number.isFinite(record.time) && record.time >= first.time ? Math.min(limit, record.time) : limit, Infinity);
            // Keep a margin before the next square or SPACE. Very fast songs get
            // a smaller interval instead of pushing arrows past their deadline.
            const gap = Math.min(interval, (deadline - first.time) * 0.8 / (count - 1));
            for (let index = 1; index < count; index++) times[begin + index] = first.time + index * gap;
        }
        begin = end;
    }
    return times;
}
if (typeof module !== 'undefined') module.exports = {sequenceAutoplay};
