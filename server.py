import os
import re
import uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import yt_dlp
import imageio_ffmpeg

BASE_DIR = Path(__file__).resolve().parent
DOWNLOADS_DIR = BASE_DIR / "downloads"
DOWNLOADS_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Karaoke Studio Pro Server")
app.mount("/downloads", StaticFiles(directory=str(DOWNLOADS_DIR)), name="downloads")


class YouTubeRequest(BaseModel):
    url: str


def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()[:100] or "youtube_mv"


@app.get("/")
async def serve_index():
    index_path = BASE_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="index.html not found")
    return FileResponse(str(index_path))


@app.get("/api/youtube/search")
async def search_youtube(q: str):
    query = q.strip()
    if not query:
        raise HTTPException(status_code=400, detail="กรุณาระบุชื่อเพลงที่ต้องการค้นหา")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch8:{query}", download=False)
            entries = info.get("entries") or []
            results = []
            for item in entries:
                vid_id = item.get("id")
                if not vid_id:
                    continue
                thumbs = item.get("thumbnails") or []
                thumb_url = thumbs[0].get("url") if thumbs else f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
                results.append({
                    "id": vid_id,
                    "title": item.get("title") or "Unknown",
                    "channel": item.get("channel") or item.get("uploader") or "",
                    "duration": item.get("duration") or 0,
                    "url": f"https://www.youtube.com/watch?v={vid_id}",
                    "thumbnail": thumb_url,
                })
            return {"results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ค้นหาไม่สำเร็จ: {str(e)}")


@app.post("/api/youtube")
async def download_youtube(req: YouTubeRequest):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="กรุณาระบุลิงก์ YouTube")

    file_id = uuid.uuid4().hex[:8]
    out_tmpl = str(DOWNLOADS_DIR / f"%(title).80s_{file_id}.%(ext)s")

    ydl_opts = {
        "format": "b[ext=mp4][height<=480]/bv*[ext=mp4][height<=480]+ba[ext=m4a]/b[height<=480]/b",
        "merge_output_format": "mp4",
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "outtmpl": out_tmpl,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": False,
        "geo_bypass": True,
        "extractor_args": {"youtube": {"player_client": ["android", "ios", "web"]}},
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            downloaded_path = Path(ydl.prepare_filename(info))
            if not downloaded_path.exists():
                # Fallback search by file_id
                matches = list(DOWNLOADS_DIR.glob(f"*_{file_id}.*"))
                if not matches:
                    raise HTTPException(status_code=500, detail="ไม่พบไฟล์ที่ดาวน์โหลด")
                downloaded_path = matches[0]

            return {
                "title": info.get("title") or "YouTube MV",
                "artist": info.get("uploader") or info.get("channel") or "",
                "duration": info.get("duration") or 0,
                "filename": downloaded_path.name,
                "url": f"/downloads/{downloaded_path.name}",
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ดาวน์โหลดไม่สำเร็จ: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
