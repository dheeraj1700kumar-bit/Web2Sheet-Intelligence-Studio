"""Private worker process: run the existing integrated research pipeline."""
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent/'workflow_engine'))
import workflow

if __name__=='__main__':
    try:
        cfg=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
        workflow.run(**cfg,progress=lambda msg: print(msg,flush=True))
    except KeyboardInterrupt:
        print('Worker interrupted.',flush=True)
        sys.exit(130)
    except Exception as exc:
        print('Workflow error: '+type(exc).__name__+': '+str(exc)[:300],flush=True)
        sys.exit(1)
