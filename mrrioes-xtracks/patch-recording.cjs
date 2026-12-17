// X-Tracks 0.13.0 starts Track Ripper before ensuring that station_id exists.
// Reuse the same database preparation and fallback as the standard recorder.
const fs = require('node:fs');
const target = '/app/server/dist/services/radioRecording.service.js';
const marker = '// Umbrel: prepare station before Track Ripper';
const original = `    if (req.trackRipper) {
        return startTrackRipperRecording(req);
    }`;
const replacement = `    if (req.trackRipper) {
        ${marker}
        if (req.stationId) {
            const exists = await ensureStationInDbById(req.stationId, req.streamUrl);
            if (!exists) req = { ...req, stationId: undefined };
        }
        return startTrackRipperRecording(req);
    }`;
const content = fs.readFileSync(target, 'utf8');
if (content.includes(marker)) process.exit(0);
if (content.split(original).length !== 2) {
    throw new Error('X-Tracks recorder has changed; review the Track Ripper patch before updating');
}
if (!process.argv.includes('--check')) fs.writeFileSync(target, content.replace(original, replacement));
