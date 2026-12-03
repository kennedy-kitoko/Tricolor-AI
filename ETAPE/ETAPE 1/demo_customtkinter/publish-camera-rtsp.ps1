param([string]$Camera = 'Web Camera')
$ErrorActionPreference = 'Stop'
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { throw 'FFmpeg est requis.' }
if (-not (docker inspect --format '{{.State.Running}}' traffic-ai-rtsp 2>$null | Where-Object { $_ -eq 'true' })) {
    throw 'Lancez le conteneur MediaMTX traffic-ai-rtsp avant de publier la caméra.'
}
& ffmpeg -hide_banner -loglevel warning -f dshow -rtbufsize 64M -i "video=$Camera" -an -vf 'scale=640:-2,fps=15' -c:v libx264 -preset ultrafast -tune zerolatency -pix_fmt yuv420p -g 15 -rtsp_transport tcp -f rtsp 'rtsp://127.0.0.1:8554/camera'
exit $LASTEXITCODE