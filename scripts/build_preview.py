from pathlib import Path
import json, gzip, base64
root=Path(__file__).resolve().parents[1]
html=(root/'index.html').read_text(encoding='utf-8')
css=(root/'css'/'explore.css').read_text(encoding='utf-8')
engine=(root/'js'/'engine.js').read_text(encoding='utf-8')
explore=(root/'js'/'explore.js').read_text(encoding='utf-8')
files=['metro-network.json','travel.json','stations.json','update-status.json','od-profiles.json','od-backtest.json']
inline={name:json.loads((root/'data'/name).read_text(encoding='utf-8')) for name in files if (root/'data'/name).exists()}
map_config=inline.get('metro-network.json',{}).get('map',{})
if map_config.get('image'):
    image=root/map_config['image']
    map_config['image']='data:image/webp;base64,'+base64.b64encode(image.read_bytes()).decode('ascii')
gz=root/'data'/'od-profiles.json.gz'
if gz.exists():
    with gzip.open(gz,'rt',encoding='utf-8') as f:inline['od-profiles.json']=json.load(f)
html=html.replace('<link rel="stylesheet" href="css/explore.css">', '<style>\n'+css+'\n</style>')
html=html.replace('<script src="js/engine.js"></script><script src="js/explore.js"></script>', '<script>window.METRO_INLINE_DATA='+json.dumps(inline,ensure_ascii=False,separators=(',',':'))+';</script>\n<script>\n'+engine+'\n</script>\n<script>\n'+explore+'\n</script>')
(root/'preview.html').write_text(html,encoding='utf-8')
print('Built preview.html', (root/'preview.html').stat().st_size, 'bytes')
