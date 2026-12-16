# English sentences -> mp3 with edge-tts, one shard at a time.
import asyncio,json,os,sys
import edge_tts
shard,of,out=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3]
os.makedirs(out,exist_ok=True)
todo=[c for i,c in enumerate(json.load(open('clips.json'))) if i%of==shard]
FALL={'en-US':'en-US-AriaNeural','en-GB':'en-GB-SoniaNeural','en-AU':'en-AU-NatashaNeural'}
async def one(c,sem):
    p=os.path.join(out,c['file'])
    async with sem:
        for k in range(8):
            v=c['voice'] if k<4 else FALL[c['voice'][:5]]
            try:
                await edge_tts.Communicate(c['text'],v,rate=c.get('rate','-4%')).save(p)
                if os.path.getsize(p)>3000: return True
            except Exception as e: print(c['file'],v,type(e).__name__,str(e)[:90])
            await asyncio.sleep(2*(k+1))
    if os.path.exists(p): os.remove(p)
    return False
async def main():
    sem=asyncio.Semaphore(3); r=await asyncio.gather(*(one(c,sem) for c in todo))
    print(sum(r),'of',len(r)); sys.exit(0 if all(r) else 1)
asyncio.run(main())
