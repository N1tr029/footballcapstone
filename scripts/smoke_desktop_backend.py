"""Exercise the frozen service, including its bundled examples and fitted model."""
from pathlib import Path
import argparse,json,subprocess,tempfile,time,urllib.request,sys


def main():
    parser=argparse.ArgumentParser();parser.add_argument('executable',type=Path);parser.add_argument('--port',type=int,default=8021);args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='hindsight-package-') as directory:
        folder=Path(directory);log=(folder/'backend.log').open('w')
        subprocess.run([str(args.executable.resolve()),'--data-dir',str(folder/'preflight'),
                        '--check-inference'],check=True,timeout=120)
        process=subprocess.Popen([str(args.executable.resolve()),'--data-dir',str(folder/'data'),'--port',str(args.port)],stdout=log,stderr=log)
        base=f'http://127.0.0.1:{args.port}'
        def request(path,post=False):
            req=urllib.request.Request(base+path,method='POST' if post else 'GET')
            with urllib.request.urlopen(req,timeout=90) as response:return json.load(response)
        try:
            for _ in range(60):
                if process.poll() is not None:raise RuntimeError((folder/'backend.log').read_text())
                try:health=request('/health');break
                except OSError:time.sleep(.5)
            else:raise RuntimeError('Packaged backend did not become healthy')
            assert health['status']=='ok' and health['plays']>0
            ffmpeg=args.executable.resolve().parent/'_internal'/('ffmpeg.exe' if sys.platform=='win32' else 'ffmpeg')
            subprocess.run([str(ffmpeg),'-version'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            assert request('/desktop/status')['backendReady']
            with urllib.request.urlopen(base+'/demo') as response:assert b'HINDSIGHT' in response.read()
            with urllib.request.urlopen(base+'/demo/app.js') as response:assert b'kitColor' in response.read()
            sample=folder/'sample.mp4'
            subprocess.run([str(ffmpeg),'-hide_banner','-loglevel','error','-y','-f','lavfi','-i',
                'color=c=green:s=320x180:r=30','-t','0.4','-c:v','mpeg4',str(sample)],check=True)
            boundary='hindsight-smoke'
            body=(f'--{boundary}\r\nContent-Disposition: form-data; name="autoAnalyze"\r\n\r\nfalse\r\n'
                  f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="sample.mp4"\r\nContent-Type: video/mp4\r\n\r\n').encode()+sample.read_bytes()+f'\r\n--{boundary}--\r\n'.encode()
            upload=urllib.request.Request(base+'/video/uploads',data=body,headers={'Content-Type':'multipart/form-data; boundary='+boundary})
            with urllib.request.urlopen(upload) as response:vid=json.load(response)['videoId']
            payload={'videoId':vid,'name':'preview','startFrame':0,'stopFrame':12}
            create=urllib.request.Request(base+'/video/clips',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(create) as response:assert response.status==200
            with urllib.request.urlopen(base+'/video/clips/preview/source-preview.mp4') as response:
                preview=folder/'preview.mp4';preview.write_bytes(response.read())
            import cv2
            cap=cv2.VideoCapture(str(preview));codec=int(cap.get(cv2.CAP_PROP_FOURCC));ok,_=cap.read();cap.release()
            assert ok and ''.join(chr((codec>>(8*i))&255) for i in range(4)) in ('avc1','h264')
            play=request('/video/examples/nw_michigan_auto/tracking')
            assert len(play['players'])==22
            review=request('/video/examples/nfl_sf_sea_auto/review',post=True)
            assert review['forecast']['simulated'] and review['forecast']['simulationStartFrameId']>0
            future=review['forecast']['frames'][review['forecast']['simulationStartFrameId']-1:]
            assert all(frame['ball']['dataOrigin']=='model_alternative_path' for frame in future)
            print(json.dumps({'health':health,'examplePlayers':len(play['players']),'forecastFrames':len(review['forecast']['frames'])}))
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
            log.close()

if __name__=='__main__':main()
