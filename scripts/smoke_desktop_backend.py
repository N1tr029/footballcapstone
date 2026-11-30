"""Exercise the frozen service, including its bundled examples and fitted model."""
from pathlib import Path
import argparse,json,subprocess,tempfile,time,urllib.request,sys


def main():
    parser=argparse.ArgumentParser();parser.add_argument('executable',type=Path);parser.add_argument('--port',type=int,default=8021);args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='hindsight-package-') as directory:
        folder=Path(directory);log=(folder/'backend.log').open('w')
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
            play=request('/video/examples/nw_michigan_auto/tracking')
            assert len(play['players'])==21
            review=request('/video/examples/nfl_sf_sea_auto/review',post=True)
            assert review['forecast']['simulated'] and review['forecast']['simulationStartFrameId']>0
            print(json.dumps({'health':health,'examplePlayers':len(play['players']),'forecastFrames':len(review['forecast']['frames'])}))
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
            log.close()

if __name__=='__main__':main()
