"""Make contact sheets and colour-managed web copies on this Mac."""
from catalog import *
import subprocess, hashlib, shutil, uuid
FF=shutil.which('ffmpeg') or 'ffmpeg'
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as fin:
  for b in iter(lambda:fin.read(4*1024*1024),b''):h.update(b)
 return h.hexdigest()
def probe(p):
 log=subprocess.run([FF,'-hide_banner','-i',p],capture_output=True,text=True,errors='replace').stderr
 m=re.search(r'Duration: (\d+):(\d+):([\d.]+)',log)
 stream=re.search(r'Video: [^\n]+',log)
 audio=re.search(r'^\s*Stream #0:\d+[^\n]*?: Audio: ([^\n]+)',log,re.M)
 require(m and stream,'无可读视频 '+str(p))
 sec=int(m[1])*3600+int(m[2])*60+float(m[3])
 stamp=re.search(r'creation_time\s*:\s*([^\s;]+)',log)
 t=p.stat().st_mtime if not stamp else datetime.datetime.fromisoformat(stamp[1].replace('Z','+00:00')).timestamp()
 return dict(duration=round(sec,3),created=t,video=stream[0],audio=audio[1] if audio else None)
def filters(meta):
 v=meta['video']
 if 'arib-std-b67'in v or 'smpte2084'in v:
  transfer='arib-std-b67' if 'arib-std-b67'in v else 'smpte2084'
  nominal,peak=('850','1.25') if transfer=='arib-std-b67' else ('150','7')
  # HDR -> linear light -> BT.709 gamut -> SDR shoulder and limited range
  return ('zscale=pin=bt2020:tin='+transfer+':min=bt2020nc:t=linear:npl='+nominal+',format=gbrpf32le,'
     'zscale=p=bt709,tonemap=tonemap=mobius:param=0.35:desat=1.5:peak='+peak+','
     'zscale=t=bt709:m=bt709:r=tv:dither=error_diffusion,format=yuv420p,')
 if 'bt2020'in v:return 'colorspace=all=bt709:format=yuv420p,'
 return ''
def video(src,dest,before,after,*,sound=None):
 dest.parent.mkdir(parents=True,exist_ok=True)
 tmp=dest.with_name('.'+uuid.uuid4().hex+dest.suffix)
 args=[FF,'-v','error','-nostdin','-threads','3','-filter_threads','2','-filter_complex_threads','1',*before,'-i',src,'-sn','-map_metadata','-1','-map_chapters','-1',*after,*(sound or ['-an']),tmp]
 subprocess.run(list(map(str,args)),check=True)
 require(tmp.is_file()and tmp.stat().st_size,'无输出')
 tmp.replace(dest)
def sample(meta,out,fraction):
 video(meta['path'],out,['-ss',max(0,min(meta['duration']-.15,meta['duration']*fraction))],['-vf',filters(meta)+"scale='min(iw,1280)':-2:out_range=pc",'-frames:v',1,'-q:v',2])
def audio_options(track):
 if not track:return ['-an']
 # The first audio track only. Keep compatible AAC-LC samples unchanged.
 if track.startswith('aac (LC)') and re.search(r', (44100|48000) Hz, (mono|stereo),',track):
  codec=['-c:a','copy']
 else:
  codec=['-c:a','aac','-b:a','128k','-ar','48000','-ac','1' if ', mono,' in track else '2']
 return ['-map','0:a:0',*codec]
def check_audio(path,expected):
 info=probe(path)
 track=info['audio']
 require(bool(track)==expected and (not track or track.startswith('aac (LC)')),'回放音轨缺失或格式不符 '+path.name)
 return info
def can_remux(meta):
 # Only copy progressive, short-GOP SDR web video. Re-encode HDR, rotations,
 # high bitrates, sparse keyframes and formats requiring conversion.
 v=meta['video']
 size=re.search(r', (\d+)x(\d+).*?, (\d+) kb/s, ([0-9.]+) fps',v)
 if not (size and re.match(r'Video: h264 \((High|Main|Constrained Baseline|Baseline)\) \(avc1 ',v)
         and 'yuv420p(tv, bt709, progressive)' in v):return False
 w,h,kbps,fps=map(float,size.groups())
 if not (0<w<=1920 and 0<h<=1080 and 0<kbps<=3200 and 0<fps<=60):return False
 cmd=[FF,'-hide_banner','-nostdin','-nostats','-threads','2','-skip_frame','nokey','-i',meta['path'],
      '-map','0:V:0','-vf','showinfo=checksum=0','-an','-f','null','-']
 run=subprocess.run(cmd,capture_output=True,text=True,errors='replace')
 if run.returncode or re.search(r'rotation|displaymatrix|display matrix|stereo3d|mastering display|Dolby Vision',run.stderr,re.I):return False
 key=[float(t) for t in re.findall(r'pts_time:([0-9.]+)\s[^\n]*iskey:1',run.stderr)]
 return bool(key and key[0]<=.04 and all(0<b-a<=1.10 for a,b in zip(key,key[1:]))
             and -.1<=meta['duration']-key[-1]<=1.10)

def standardize(meta,out):
 track=meta['audio'] if 'audio' in meta else probe(meta['path'])['audio']
 vf=filters(meta)+"scale=w='min(1920,iw)':h='min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p"
 if can_remux(meta):
  video(meta['path'],out,[],['-map','0:V:0','-c:v','copy','-map_metadata:s','-1','-movflags','+faststart+write_colr'],sound=audio_options(track))
 else:
  video(meta['path'],out,[],['-map','0:V:0','-vf',vf,'-c:v','libx264','-threads',5,'-preset','veryfast','-crf',16,'-pix_fmt','yuv420p','-force_key_frames','expr:gte(t,n_forced*1)','-color_range','tv','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-movflags','+faststart+write_colr'],sound=audio_options(track))
 info=check_audio(out,bool(track))
 require(abs(info['duration']-meta['duration'])<1.0 and 'bt709'in info['video'] and 'h264'in info['video'],'时长或颜色异常 '+out.name)
def gif(src,dest,a,b):
 fx="[0:V:0]fps=15,scale='min(iw,960)':-2:flags=lanczos:in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb24,split[u][v];[u]palettegen=max_colors=256:stats_mode=full[p];[v][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
 video(src,dest,['-ss',a,'-t',round(b-a,3)],['-filter_complex',fx,'-loop',0,'-final_delay',7])
 require(abs(probe(dest)['duration']-(b-a))<.21,'动图时长异常 '+dest.name)
def sheets(src,dest,begin,end,fps):
 require(0<=begin<end and 0<fps<=60,'帧范围错误')
 dest.mkdir(parents=True,exist_ok=True)
 vf=f'fps={fps}:round=up,scale=480:-2:in_color_matrix=bt709:in_range=tv:out_range=pc,tile=3x4:padding=2:margin=2'
 subprocess.run([str(FF),'-v','error','-nostdin','-y','-threads','3','-ss',str(begin),'-t',str(end-begin),'-i',str(src),'-vf',vf,'-q:v','2','-fps_mode','passthrough',str(dest/'%05d.jpg')],check=True)
 pics=sorted(dest.glob('*.jpg')); require(pics,'未生成帧')
 put(dest/'frames.json',{p.name:[round(begin+(i*12+j)/fps,3)for j in range(12)if begin+(i*12+j)/fps<end] for i,p in enumerate(pics)})
 return len(pics)
