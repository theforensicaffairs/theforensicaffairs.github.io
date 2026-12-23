"""Fetch public headline feeds, not full articles. Retains last good snapshot."""
import json, re, sys, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from hashlib import sha256
ROOT = Path(__file__).resolve().parent
STATES = ["Andhra Pradesh","Arunachal Pradesh","Assam","Bihar","Chhattisgarh","Goa","Gujarat","Haryana","Himachal Pradesh","Jharkhand","Karnataka","Kerala","Madhya Pradesh","Maharashtra","Manipur","Meghalaya","Mizoram","Nagaland","Odisha","Punjab","Rajasthan","Sikkim","Tamil Nadu","Telangana","Tripura","Uttar Pradesh","Uttarakhand","West Bengal","Andaman and Nicobar Islands","Chandigarh","Dadra and Nagar Haveli and Daman and Diu","Delhi","Jammu and Kashmir","Ladakh","Lakshadweep","Puducherry"]
TOPICS = {
"Forensic Medicine": '"forensic medicine" OR medicolegal OR "medical examiner"',
"Legal Medicine": '"medical negligence" OR "medical ethics" OR "medico legal"',
"Forensic Pathology": '"forensic pathology" OR "postmortem examination" OR "autopsy report"',
"Forensic Toxicology": '"forensic toxicology" OR "toxicology report"',
"Crime & Investigation": '"forensic evidence" OR "DNA evidence" OR "crime scene investigation"',
"Judgments": '("forensic evidence" OR "medical negligence" OR "postmortem" OR "medico legal") (judgment OR judgement OR court OR ruling)'
}
# Avoid graphic/sensational titles and coverage of mass attacks; headline-only aggregation.
EXCLUDE = re.compile(r'\b(mass\s+(shooting|murder|killing|casualty)|massacre|terrorist|terror attack|school shooting|gunman|shooting spree|bombing|suicide method|graphic|gory|how to kill)\b', re.I)
RELEVANT = re.compile(r'forensic|medico.?legal|medical examiner|autops|post.?mortem|toxicolog|DNA evidence|medical negligence|medical ethics|crime scene', re.I)
def classify(t):
    if re.search(r'court|judg[em]|ruling|verdict|tribunal',t,re.I): return 'Judgments'
    if re.search(r'toxicolog|poison|drug testing',t,re.I): return 'Forensic Toxicology'
    if re.search(r'autops|post.?mortem|patholog',t,re.I): return 'Forensic Pathology'
    if re.search(r'negligence|medical ethics|medico.?legal',t,re.I): return 'Legal Medicine'
    if re.search(r'crime|police|murder|investigat|DNA',t,re.I): return 'Crime & Investigation'
    return 'Forensic Medicine'
def fetch(job):
    region, state, category, query = job
    locale = 'IN' if region=='India' else 'US'
    url = 'https://news.google.com/rss/search?' + urllib.parse.urlencode({'q':query+' when:14d','hl':'en-'+locale,'gl':locale,'ceid':locale+':en'})
    try:
        req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (compatible; TheForensicAffairs/1.0)'})
        with urllib.request.urlopen(req,timeout=18) as res: root=ET.fromstring(res.read(3000000))
        rows=[]
        for item in root.findall('./channel/item')[:18]:
            headline=item.findtext('title','').strip()
            source=item.findtext('source','').strip()
            link=item.findtext('link','').strip()
            if source and headline.endswith(' - '+source): headline=headline[:-len(source)-3]
            if not headline or not source or not RELEVANT.search(headline) or EXCLUDE.search(headline) or not link.startswith('https://news.google.com/'): continue
            try: date=parsedate_to_datetime(item.findtext('pubDate')).astimezone(timezone.utc)
            except Exception: continue
            if date < datetime.now(timezone.utc)-timedelta(days=15): continue
            if date > datetime.now(timezone.utc)+timedelta(hours=1): continue
            detected=[s for s in STATES if re.search(r'(?<!\w)'+re.escape(s)+r'(?!\w)',headline,re.I)]
            if state and state not in detected: detected.append(state)
            actual='India' if region=='India' or detected or re.search(r'\bIndia\b',headline,re.I) else 'World'
            kind=classify(headline)
            rows.append({'id':sha256((headline.casefold()+source.casefold()).encode()).hexdigest()[:20],'title':headline,'source':source,'url':link,'date':date.isoformat(),'category':kind,'region':actual,'states':detected,'summary':'','discovery': 'Automated headline; open publisher for context.'})
        return True,rows
    except Exception as e:
        print('Feed unavailable:', region, state or category, str(e)[:160],file=sys.stderr)
        return False,[]
def main():
    path=ROOT/'news.json'
    old=json.loads(path.read_text())
    jobs=[]
    for topic,q in TOPICS.items():
        jobs += [('World',None,topic,q),('India',None,topic,'('+q+') India')]
    for state in STATES: jobs.append(('India',state,None,'("forensic" OR "autopsy" OR "toxicology" OR "medical negligence" OR "crime scene") "'+state+'"'))
    with ThreadPoolExecutor(max_workers=5) as pool: results=list(pool.map(fetch,jobs))
    fresh=[row for success, rows in results for row in rows]
    ok=sum(1 for success,_ in results if success)
    if not fresh: print('No usable new items; preserving previous edition'); return
    merged={}
    for a in old.get('articles',[])+fresh:
        key=re.sub(r'\W+',' ',a['title'].casefold()).strip()+'|'+a['source'].casefold()
        if key in merged:
            prior=merged[key]; prior['states']=sorted(set(prior.get('states',[])+a.get('states',[])))
            if a['region']=='India': prior['region']='India'
        else: merged[key]=a
    cutoff=datetime.now(timezone.utc)-timedelta(days=30)
    articles=sorted((a for a in merged.values() if datetime.fromisoformat(a['date'])>=cutoff),key=lambda a:a['date'],reverse=True)[:900]
    payload={'updated':datetime.now(timezone.utc).isoformat(),'status':'updated' if ok==len(jobs) else 'partial','feeds':{'successful':ok,'total':len(jobs)},'articles':articles}
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')));tmp.replace(path)
    print(f'{ok}/{len(jobs)} feeds available; {len(articles)} articles')
if __name__=='__main__': main()
