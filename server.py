import replicate
import os,json,getpass,urllib.request,urllib.error,urllib.parse,time,threading,re
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
KEY=os.environ.get('SERPER_API_KEY','')
TOKEN=os.environ.get('REPLICATE_API_TOKEN','')
HTML=Path(__file__).with_name('index.html').read_bytes()
LOCK=threading.Lock(); attempts=0; CREDIT_FILE=Path(os.environ.get("CREDIT_FILE",str(Path(__file__).with_name("search_usage.txt")))); searches=int(CREDIT_FILE.read_text()) if CREDIT_FILE.exists() else 0
class Handler(BaseHTTPRequestHandler):
 def reply(self,status,data,kind='application/json'):
  self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();
  if self.command != "HEAD": self.wfile.write(data)
 def js(self,status,obj): self.reply(status,json.dumps(obj).encode())
 def do_HEAD(self): self.do_GET()
 def do_GET(self):
  if self.path.split('?')[0] in ('/', '/index.html'): self.reply(200,HTML,'text/html; charset=utf-8')
  else: self.js(404,{'error':'Not found'})
 def do_POST(self):
  global attempts, searches
  if self.path in ("/api/search","/api/kits"): return self.js(503,{"error":"Live searches coming soon."})
  if self.path=="/api/render": return self.js(503,{"error":"Automatic rendering is temporarily unavailable during public beta."})
  if self.headers.get('Origin')!=os.environ['PUBLIC_ORIGIN']: return self.js(403,{'error':'Open dashboard at http://localhost:8765'})
  if self.path not in ('/api/search','/api/render','/api/kits'): return self.js(404,{'error':'Not found'})
  try:
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=(4096 if self.path in ('/api/search','/api/kits') else 12*1024*1024): raise ValueError()
   data=json.loads(self.rfile.read(n))
   if self.path in ('/api/search','/api/kits'):
    q=data['q']; assert isinstance(q,str) and 0<len(q)<=300
   else:
    prompt=data['prompt']; image=data['image']; assert isinstance(prompt,str) and 0<len(prompt)<=6000 and isinstance(image,str)
    assert re.match(r'^data:image/(jpeg|png|webp);base64,',image) or (urllib.parse.urlsplit(image).scheme=='https' and urllib.parse.urlsplit(image).hostname)
  except Exception: return self.js(400,{'error':'Invalid input or image too large. Use JPEG, PNG or WebP.'})
  if self.path in ('/api/search','/api/kits'):
   try:
    with LOCK:
     if searches>=50: return self.js(429,{"error":"Beta search limit reached. Please try again later."})
     searches+=1
     CREDIT_FILE.write_text(str(searches))
    req=urllib.request.Request(('https://google.serper.dev/shopping' if self.path=='/api/kits' else 'https://google.serper.dev/images'),data=json.dumps({'q':q,'num':10}).encode(),headers={'X-API-KEY':KEY,'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=30) as res: result=json.load(res)
    if self.path=='/api/kits': return self.js(200,{'products':result.get('shopping',[])})
    return self.js(200,{'images':result.get('images',[])})
   except urllib.error.HTTPError as e: return self.js(502,{'error':f'Serper returned HTTP {e.code}; check key and credits'})
   except Exception: return self.js(502,{'error':'Unable to reach Serper'})
  if not TOKEN: return self.js(503,{'error':'Replicate token missing'})
  with LOCK:
   if attempts>=1: return self.js(429,{'error':'One render attempt per server session. Check billing before restarting for another attempt.'})
   attempts+=1
  try:
   client = replicate.Client(api_token=TOKEN)
   output = client.run(
    "black-forest-labs/flux-2-pro",
    input={
     "prompt": prompt,
     "input_images": [image],
     "aspect_ratio": "match_input_image",
     "resolution": "1 MP",
     "output_format": "jpg",
     "safety_tolerance": 2,
     "output_quality": 90
    }
   )
   img = output.read()
   if len(img)>12*1024*1024 or not img.startswith(b'\xff\xd8'):
    raise ValueError("Invalid output image")
   self.reply(200,img,'image/jpeg')
  except Exception as e:
   print("Replicate SDK error:", str(e), flush=True)
   self.js(502,{'error':'Replicate SDK error. See terminal for details.'})
print('Zzzappit Public Beta server ready',flush=True)
ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8765'))),Handler).serve_forever()
