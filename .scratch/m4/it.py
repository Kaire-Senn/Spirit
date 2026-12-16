import json,urllib.request,secrets,sys
B='http://127.0.0.1:8080/api/v1'; S='/Users/Mystic/Spirit/.scratch/m1-e2e/'
A=open(S+'admin.token').read().strip(); Q=open(S+'qa.token').read().strip()
def call(m,p,tok,body=None,raw=False):
    r=urllib.request.Request(B+p,method=m,data=None if body is None else json.dumps(body).encode(),headers={'Authorization':'Bearer '+tok,'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(r) as res: d=res.read(); return res.status,(d if raw else (json.loads(d) if d else None)),res.headers
    except urllib.error.HTTPError as e:
        d=e.read(); 
        try: d=json.loads(d)
        except Exception: d=d[:80]
        return e.code,d,e.headers
pw=secrets.token_urlsafe(12)
s,u,_=call('POST','/admin/users',A,{'username':'qa_viewer','password':pw,'displayName':'qa_只读员工','roles':['REVIEWER']}); print('create viewer',s, u.get('id') if s<300 else u)
vid=u['id']
s,p,_=call('GET','/admin/projects/1',A); members=[{k:m.get(k) for k in ('userId','memberName','duty','accessRole','department','contact')} for m in p['members']]
members.append({'userId':vid,'memberName':'qa_只读员工','accessRole':'VIEWER'})
s,_,_=call('PUT','/admin/projects/1/members',A,{'members':members}); print('add viewer',s)
s,login,_=call('POST','/auth/login','',{'username':'qa_viewer','password':pw}); V=login['token'] if s==200 else None; print('viewer login',s, list(login.keys()) if s==200 else login)
open('viewer.token','w').write(V or '')
# viewer reads
for path in ['/me/projects/1','/me/projects/1/reports','/me/projects/1/review-tasks','/me/review-tasks/1','/me/review-tasks/1/issues']:
    s,d,_=call('GET',path,V); print('viewer GET',path,s, (d.get('accessRole'),d.get('projectStatus')) if path=='/me/review-tasks/1' and s==200 else '')
s,d,_=call('GET','/me/review-tasks/1/export?type=issues',V,raw=True); print('viewer export',s,len(d) if s==200 else d)
# viewer writes
print('viewer create', call('POST','/me/review-tasks',V,{'reportId':1,'expertGroupId':1,'depth':'QUICK'})[:2])
print('viewer cancel', call('POST','/me/review-tasks/1/cancel',V)[:2])
print('viewer confirm', call('PUT','/me/review-tasks/1/issues/3',V,{'reviewStatus':'ACCEPTED'})[:2])
# owner confirm still ok, then revert
print('owner confirm', call('PUT','/me/review-tasks/1/issues/3',Q,{'reviewStatus':'ACCEPTED'})[0], call('PUT','/me/review-tasks/1/issues/3',Q,{'reviewStatus':'PENDING'})[0])
# workbench
s,w,h=call('GET','/me/workbench',Q); print('workbench',s,w['stats'],len(w['recentTasks']),w['recentTasks'][0].get('projectName'),h.get('Cache-Control'))
s,w,_=call('GET','/me/workbench',V); print('viewer workbench',s,w['stats'])
s,w,_=call('GET','/me/workbench',A); print('admin(non-member) workbench',s,w['stats'],len(w['recentTasks']))
# overview + logs
s,o,h=call('GET','/admin/overview?days=7',A); print('overview',s,o['tasks']['total'],o['tokens']['total'],o['latency']['averageMs'],len(o['tasks']['daily']),h.get('Cache-Control'))
print('overview bad', call('GET','/admin/overview?days=9',A)[:2])
s,m,_=call('GET','/admin/model-calls?page=0&size=3',A); print('model-calls',s,m['total'], m['items'][0] if m['items'] else None)
s,e,_=call('GET','/admin/error-logs?page=0&size=5',A); print('error-logs',s,e['total'],[ (x['source'],x['errorCode']) for x in e['items']])
print('viewer admin', call('GET','/admin/overview',V)[:2])
