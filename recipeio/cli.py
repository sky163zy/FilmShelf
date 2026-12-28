"""macOS embedded helper. The native picker supplies the path separately from UI requests."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from recipeio.exchange import Collection

if __name__=='__main__':
    if sys.argv[1:]==['--check']:
        print('{"offline":true}')
    else:
        data=json.load(sys.stdin.buffer)
        library=Collection(sys.argv[1],{r['id']:r for r in data['base']},data['cameras'])
        req=data['request']
        result=({'phase':'loaded'} if req['action']=='load' else library.transfer(req,sys.argv[2]))
        if result['phase'] in ('loaded','added'):
            result['rows']=list(library.rows().values())
            result['storageError']=library.error
        print(json.dumps(result,ensure_ascii=True))
