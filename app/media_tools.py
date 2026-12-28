"""Local, bounded creative processing. No network inputs to FFmpeg."""
import json, os, re, shutil, subprocess, tempfile, warnings
from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageDraw, ImageOps
Image.MAX_IMAGE_PIXELS=32_000_000
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)
@lru_cache(maxsize=1)
def ffmpeg():
    t=shutil.which('ffmpeg')
    if t:return t
    try:
        import imageio_ffmpeg
        t=imageio_ffmpeg.get_ffmpeg_exe()
        return t if Path(t).is_file() else None
    except Exception:return None

def run(args,timeout=180,check=True):
    cmd=[ffmpeg() or 'ffmpeg','-hide_banner','-loglevel','error','-nostdin']+args
    return subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=check,creationflags=FLAGS)

def image_preview(src,dest):
    with warnings.catch_warnings():
        warnings.simplefilter('error',Image.DecompressionBombWarning)
        with Image.open(src) as im:
            if im.format not in ('JPEG','PNG','WEBP','GIF'):raise ValueError('Unsupported raster image format.')
            if im.width*im.height>32_000_000:raise ValueError('Image exceeds the pixel safety limit.')
            im=ImageOps.exif_transpose(im)
            im.thumbnail((1280,1280),Image.Resampling.LANCZOS)
            if im.mode=='RGBA' or 'transparency' in im.info:
                rgba=im.convert('RGBA');bg=Image.new('RGB',rgba.size,'white');bg.paste(rgba,mask=rgba.getchannel('A'));im=bg
            else:im=im.convert('RGB')
            im.save(dest,'JPEG',quality=88,optimize=True)
            return {'width':im.width,'height':im.height,'mime':'image/jpeg'}

def duration(path):
    if not ffmpeg():raise ValueError('FFmpeg is unavailable. Install FFmpeg or re-run Studio setup.')
    cmd=[ffmpeg(),'-hide_banner','-nostdin','-protocol_whitelist','file,pipe','-i',str(path.resolve())]
    result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,creationflags=FLAGS)
    data=result.stderr.decode('utf-8','replace')
    if not re.search(r'Stream #.*Video:',data):raise ValueError('No decodable video stream was found.')
    found=re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)',data)
    if not found:raise ValueError('No finite video duration found. Live streams are not supported.')
    h,m,s=map(float,found.groups())
    total=h*3600+m*60+s
    if not 0<total<=3600:raise ValueError('Unsupported video duration.')
    return total

def video_preview(src,dest):
    with src.open('rb') as f:magic=f.read(32)
    if not (magic[4:8]==b'ftyp' or magic.startswith(b'\x1a\x45\xdf\xa3') or (magic.startswith(b'RIFF') and magic[8:12]==b'AVI ') or magic[4:8] in (b'mdat',b'moov',b'wide')):raise ValueError('Expected a supported local MP4, MOV, WebM, MKV or AVI container.')
    total=duration(src);clip=min(total,180.0)
    try:
        run(['-protocol_whitelist','file,pipe','-threads','1','-i',str(src.resolve()),'-map','0:v:0','-an','-sn','-dn','-t',str(clip),'-vf',"scale=720:720:force_original_aspect_ratio=decrease:force_divisible_by=2",'-c:v','libx264','-threads','2','-preset','veryfast','-crf','28','-pix_fmt','yuv420p','-movflags','+faststart','-y',str(dest.resolve())],timeout=240)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as e:raise ValueError('FFmpeg could not prepare a silent video preview. Try a shorter local MP4.') from e
    return {'duration':round(clip,2),'source_duration':round(total,2),'clipped':total>180,'mime':'video/mp4','audio':'removed'}

def frame_sheet(path,kind,dest,seconds=None):
    if kind!='video':
        d=image_preview(path,dest)
        return {'sample_times':[],'input_kind':kind,'width':d['width'],'height':d['height']}
    total=duration(path)
    # Opening, three-second hook, and middle/end evidence; distinct timestamps.
    proposal=[min(.25,total*.1),min(2.5,total*.35),total*.8]
    times=sorted(set(round(max(0,min(t,total-.08)),2) for t in proposal))
    pics=[];actual=[]
    with tempfile.TemporaryDirectory() as tmp:
        for i,t in enumerate(times):
            f=Path(tmp)/f'{i}.jpg'
            try:
                run(['-protocol_whitelist','file,pipe','-ss',str(t),'-threads','1','-i',str(path.resolve()),'-map','0:v:0','-frames:v','1','-vf','scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2','-y',str(f)],timeout=45)
                if f.is_file():
                    with Image.open(f) as im:pics.append(im.convert('RGB').copy())
                    actual.append(t)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired):continue
    if not pics:raise ValueError('No sampled video frames could be decoded.')
    # Compact square contact sheet, one Gemma request instead of one per frame.
    w,h=480,320
    canvas=Image.new('RGB',(w*2,h*2),(20,28,35));d=ImageDraw.Draw(canvas)
    for i,(im,t) in enumerate(zip(pics,actual)):
        x=(i%2)*w;y=(i//2)*h;im.thumbnail((w-12,h-32),Image.Resampling.LANCZOS)
        canvas.paste(im,(x+(w-im.width)//2,y+25+(h-25-im.height)//2))
        d.text((x+10,y+7),f'FRAME {i+1} | {t:.2f} sec',fill='white')
    canvas.save(dest,'JPEG',quality=87)
    return {'sample_times':actual,'input_kind':'video_samples','duration':round(total,2),'audio':'not analyzed'}
