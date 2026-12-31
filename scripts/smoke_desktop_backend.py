"""Exercise the frozen service, including its bundled examples and fitted model."""
from pathlib import Path
import argparse,json,subprocess,tempfile,time,urllib.request,sys


def check_reader(executable):
    import base64
    import cv2
    import numpy as np
    helper = executable.parent / '_internal' / ('jersey-ocr.exe' if sys.platform=='win32' else 'jersey-ocr')
    assert helper.is_file(), f'Missing packaged text reader: {helper}'
    ok, image = cv2.imencode('.png', np.zeros((128, 240, 3), np.uint8))
    assert ok
    crops = [json.dumps(dict(png=base64.b64encode(image).decode(), scoreboard=caption))
             for caption in (False, True)]
    result = subprocess.run([str(helper), '--stream'], input=('\n'.join(crops)+'\n').encode(),
                            capture_output=True, timeout=30, check=True)
    header, number, caption = result.stdout.splitlines()
    assert header == b'jersey-ocr-v1' and json.loads(number) == [] and json.loads(caption) == []


def main():
    parser=argparse.ArgumentParser();parser.add_argument('executable',type=Path);parser.add_argument('--port',type=int,default=8021);args=parser.parse_args()
    check_reader(args.executable.resolve())
    with tempfile.TemporaryDirectory(prefix='hindsight-package-') as directory:
        folder=Path(directory);log=(folder/'backend.log').open('w')
        subprocess.run([str(args.executable.resolve()),'--data-dir',str(folder/'preflight'),
                        '--check-inference'],check=True,timeout=120)
        process=subprocess.Popen([str(args.executable.resolve()),'--data-dir',str(folder/'data'),'--port',str(args.port)],stdout=log,stderr=log)
        base=f'http://127.0.0.1:{args.port}'
        def request(path,post=False,payload=None,timeout=90):
            req=urllib.request.Request(base+path,data=json.dumps(payload).encode() if payload else None,
                headers={'Content-Type':'application/json'} if payload else {},method='POST' if post or payload else 'GET')
            with urllib.request.urlopen(req,timeout=timeout) as response:return json.load(response)
        try:
            deadline=time.monotonic()+120
            while time.monotonic()<deadline:
                if process.poll() is not None:raise RuntimeError((folder/'backend.log').read_text())
                try:health=request('/health',timeout=3);break
                except OSError:time.sleep(.5)
            else:raise RuntimeError('Packaged backend did not become healthy in 120s\n'+(folder/'backend.log').read_text())
            assert health['status']=='ok' and health['plays']>0
            ffmpeg=args.executable.resolve().parent/'_internal'/('ffmpeg.exe' if sys.platform=='win32' else 'ffmpeg')
            subprocess.run([str(ffmpeg),'-version'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            assert request('/desktop/status')['backendReady']
            with urllib.request.urlopen(base+'/demo') as response:
                page=response.read()
                assert all(label in page for label in (b'HINDSIGHT',b'Video uploads',b'Data',b'id="footage"',b'id="mark-form"'))
            with urllib.request.urlopen(base+'/demo/app.js') as response:
                script=response.read()
                assert b'kitColor' in script and b'URL.createObjectURL' in script
            # Verify both tracking modes in the packaged API without queuing
            # heavyweight video analysis on a synthetic field.
            route=request('/openapi.json')['paths']['/video/clips/{name}/reanalyze']['post']
            identity=next(p for p in route['parameters'] if p['name']=='identity' and p['in']=='query')
            assert identity['schema']['default']=='flow' and set(identity['schema']['enum'])=={'flow','sam2'}
            assert request('/video/clips')['clips']==[], 'A fresh upload library must not contain demos'
            assert request('/video/examples')['examples'], 'Demo videos must remain available separately'
            sample=folder/'sample.mp4'
            subprocess.run([str(ffmpeg),'-hide_banner','-loglevel','error','-y','-f','lavfi','-i',
                'color=c=green:s=320x180:r=30','-t','1.2','-c:v','mpeg4',str(sample)],check=True)
            boundary='hindsight-smoke'
            body=(f'--{boundary}\r\nContent-Disposition: form-data; name="autoAnalyze"\r\n\r\nfalse\r\n'
                  f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="sample.mp4"\r\nContent-Type: video/mp4\r\n\r\n').encode()+sample.read_bytes()+f'\r\n--{boundary}--\r\n'.encode()
            upload=urllib.request.Request(base+'/video/uploads',data=body,headers={'Content-Type':'multipart/form-data; boundary='+boundary})
            with urllib.request.urlopen(upload) as response:vid=json.load(response)['videoId']
            payload={'videoId':vid,'name':'preview','startFrame':3,'stopFrame':36}
            create=urllib.request.Request(base+'/video/clips',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(create) as response:assert response.status==200
            clip=request('/video/clips')['clips'][0]
            assert clip['clip']=='preview' and clip['sourceFilename']=='sample.mp4' and clip['sourceVideoId']==vid
            assert 'sample.mp4' in clip['displayTitle']
            with urllib.request.urlopen(base+'/video/clips/preview/source-preview.mp4') as response:
                preview=folder/'preview.mp4';preview.write_bytes(response.read())
            import cv2
            cap=cv2.VideoCapture(str(preview));codec=int(cap.get(cv2.CAP_PROP_FOURCC));ok,_=cap.read();cap.release()
            assert ok and ''.join(chr((codec>>(8*i))&255) for i in range(4)) in ('avc1','h264')
            # Exercise the frozen implementation, not the repository's Python:
            # a saved carrier spike must be corrected through both public formats.
            frames=[{'t':i/10,'players':{'p':{'x':40+i*.5,'y':20},'d':{'x':50,'y':30}},
                     'ball':{'x':40+i*.5,'y':20,'source':'carrier'},
                     'events':['ball_snap'] if i==0 else []} for i in range(9)]
            frames[4]['ball']={'x':80,'y':45,'source':'carrier'}
            raw={'meta':{'source':'vision','rate':10,'fps_in':30,
                         'clip':{'start_frame':3,'stop_frame':36,'snap_source_frame':6}},
                 'roster':{'p':{'id':'p','team':'teamA'},'d':{'id':'d','team':'teamB'}},'frames':frames}
            fixture=folder/'data/runs/preview/track.json';fixture.parent.mkdir(parents=True,exist_ok=True)
            fixture.write_text(json.dumps(raw))
            corrected=request('/video/clips/preview/tracking')
            assert corrected['sourceVideo']=={'url':'/video/clips/preview/source-preview.mp4',
                'startSeconds':.1,'snapSeconds':.1,'videoId':vid}
            assert len(corrected['provenance']['ball']['consistency']['rejectedObservations'])==1
            assert corrected['frames'][4]['ball']['dataOrigin']=='interpolated'
            manifest=request('/video/clips/preview/tracking/metadata')
            assert manifest['ballSourcesByFrame']['5']=='interpolated'
            row=next(r for r in request('/video/clips/preview/tracking/rows') if r['frameId']==5 and r['club']=='football')
            assert row['x']==42 and row['y']==20
            assert request('/video/clips/preview/track/raw')==raw
            play=request('/video/examples/nw_michigan_auto/tracking')
            assert len(play['players'])==22
            review=request('/video/examples/nfl_sf_sea_auto/review',post=True)
            assert review['forecast']['simulated'] and review['forecast']['simulationStartFrameId']>0
            future=review['forecast']['frames'][review['forecast']['simulationStartFrameId']-1:]
            assert all(frame['ball']['dataOrigin']=='model_alternative_path' for frame in future)
            # Missing offline exports must be reviewed by the frozen model too.
            dynamic=request('/plays/2022090800_1657/suggested')
            assert dynamic['suggested'] and dynamic['playId']==1657
            assert dynamic['provenance']['modelReview']['method']=='coordinate_model_runtime'
            listed=request('/suggested')['plays']
            run_review=next(p for p in listed if p['playId']=='2022090800_933')
            assert run_review['reviewOnly'] and run_review['decision']=='suggest_pass_next_time'
            assert request('/plays/2022090800_933/recommendation')['call']['type']=='pass'
            for prefix in ('/plays/2022090800_56','/video/examples/nfl_sf_sea_auto'):
                choices=request(prefix+'/what-if/options')
                assert choices['available'] and choices['passAvailable'] and choices['runAvailable']
                original=request(prefix if prefix.startswith('/plays/') else prefix+'/tracking')
                custom=request(prefix+'/what-if',payload={'kind':'pass','playerNflId':choices['receivers'][0]['nflId']})
                assert custom['playId']==original['playId'] and custom['gameId']==original['gameId']
                assert custom['scenario']['author']=='user' and not custom['suggested']
                assert 'recommendation' not in custom
                run=request(prefix+'/what-if',payload={'kind':'run','direction':'left'})
                assert run['scenario']['kind']=='run' and run['simulated']
            print(json.dumps({'health':health,'examplePlayers':len(play['players']),'forecastFrames':len(review['forecast']['frames']),
                              'playChoices':'on-demand Data review and separate pass/run illustrations passed for Data and video',
                              'sourceClarity':'separate libraries, upload filename and source timing passed',
                              'trackingModes':'Flow by default, optional SAM 2',
                              'retrospectiveBallCorrection':'passed replay JSON, BDB rows/metadata and raw preservation'}))
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
            log.close()

if __name__=='__main__':main()
