"""Public job-board discovery and explainable fit scoring. No private applications stored here."""
from __future__ import annotations
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parents[1]
OUTPUT = HERE / 'data' / 'jobs.json'
NOW = datetime.now(timezone.utc)
UA = {'User-Agent': 'CareerRadar/1.0 (personal job discovery; GitHub Actions; contact via repository)', 'Accept': 'application/json,text/html;q=0.9,*/*;q=0.8'}
SESS = requests.Session()
SESS.headers.update(UA)
BAY = re.compile(r'san francisco|bay area|mountain view|palo alto|menlo park|redwood city|san mateo|south san francisco|sunnyvale|santa clara|cupertino|san jose|oakland|berkeley|fremont|los gatos|remote.*(us|united states|usa|america)', re.I)
REMOTE = re.compile(r'\bremote\b', re.I)
TITLE = re.compile(r'analyst|analytics|business intelligence|data engineer|data scientist|strategy.{0,8}operations|revenue operations|reporting|insights|decision scientist|bi engineer', re.I)
NOT = re.compile(r'\b(internship|intern|postdoc|post-doc|director|vp|vice president|head of|account executive|recruiter|retail data collector|sales representative)\b', re.I)
SEARCH_QUERIES = [
 'site:job-boards.greenhouse.io "Data Analyst" "San Francisco" SQL',
 'site:job-boards.greenhouse.io "Analytics Engineer" ("San Francisco" OR "Bay Area")',
 'site:job-boards.greenhouse.io ("Business Intelligence" OR "Reporting Analyst") "San Francisco"',
 'site:job-boards.greenhouse.io ("Operations Analyst" OR "Strategy and Operations") "San Francisco"',
 'site:job-boards.greenhouse.io "Data Engineer" ("San Francisco" OR "Palo Alto") Python',
 'site:job-boards.greenhouse.io ("Revenue Operations Analyst" OR "Financial Data Analyst") "San Francisco"',
 'site:job-boards.greenhouse.io "Product Analyst" ("San Francisco" OR "Bay Area")'
]
A16Z_TERMS = ['Data Analyst', 'Analytics Engineer', 'Business Intelligence', 'Operations Analyst', 'Data Engineer', 'Product Analyst', 'Revenue Operations', 'Financial Analyst']


def get(url, **kwargs):
    resp = SESS.get(url, timeout=22, **kwargs)
    resp.raise_for_status()
    return resp


def canonical_url(url):
    try:
        p = urlparse(url)
        if p.scheme not in ('https', 'http') or not p.netloc:
            return ''
        query = urlencode([(k,v) for k,v in parse_qsl(p.query) if k.lower() not in ('gh_src', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term', 'source')])
        return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip('/') or '/', '', query, ''))
    except Exception:
        return ''


def date_iso(value):
    if value in (None, ''): return None
    try:
        if isinstance(value, (float,int)):
            value = value/1000 if value > 1e12 else value
            return datetime.fromtimestamp(value,tz=timezone.utc).isoformat()
        value = str(value).strip().replace('Z','+00:00')
        dt = datetime.fromisoformat(value)
        return dt.replace(tzinfo=timezone.utc).isoformat() if not dt.tzinfo else dt.astimezone(timezone.utc).isoformat()
    except (ValueError,OverflowError,TypeError):
        return None


def make_job(company, title, url, location, source, description='', posted_at=None):
    url = canonical_url(url)
    if not url or not title or not company: return None
    return {'id': hashlib.sha256(url.encode()).hexdigest()[:16], 'company': str(company).strip(), 'title': str(title).strip(), 'url': url, 'location': str(location or '').strip(), 'source': source, 'description': re.sub(r'\s+', ' ', str(description or '')).strip()[:7500], 'posted_at': date_iso(posted_at)}


def relevant(job):
    title, loc = job['title'], job['location']
    if NOT.search(title) or not TITLE.search(title): return False
    if not loc: return job['source'] == 'Greenhouse Google'  # location must be manually confirmed
    if 'Remote' in loc and not BAY.search(loc) and not re.search(r'\b(us|united states|usa)\b',loc,re.I): return False
    return bool(BAY.search(loc) or REMOTE.search(loc) and re.search(r'\b(us|united states|usa)\b',loc,re.I))


def skill_terms(s):
    pats = [ ('SQL',r'\bsql\b'), ('Python',r'\bpython\b'), ('R',r'\br language\b|\br programming\b'), ('dbt',r'\bdbt\b'), ('Dashboards',r'\bdashboard|\bbi tools?\b|\bvisualiz'), ('Data modeling',r'\bdata mod[ea]l|\bdimensional mod'), ('Automation',r'\bautomat|\bpipeline'), ('Finance',r'\bfinance|\bfinancial|\bfp&a\b|\bbilling|\bpayment'), ('GTM',r'\bgo.to.market|\bgtm\b|\bsales operations|\brevenue operations'), ('Data quality',r'\breconcil|\bdata quality|\bvalidat'),('Cloud',r'\baws\b|\bgcp\b|\bbigquery\b|\bsnowflake\b') ]
    return [label for label,pattern in pats if re.search(pattern,s,re.I)]


def years_required(s):
    vals=[]
    for m in re.finditer(r'(?<!\d)(\d{1,2})(?:\s*[-–]\s*\d{1,2})?\s*\+?\s*(?:years|yrs)\b(?:\s+of)?\s*(?:relevant|professional|work|experience|in|with|as)?',s,re.I):
        k=int(m.group(1))
        if 0 < k <= 15: vals.append(k)
    # Prefer requirements section, not random boilerplate historical years.
    section=re.search(r'(?:requirements|qualifications|what you bring|what we are looking for)(.{0,2500})',s,re.I|re.S)
    if section:
        in_section=[int(m.group(1)) for m in re.finditer(r'\b(\d{1,2})\s*\+?\s*years?\b',section.group(1),re.I)]
        in_section=[x for x in in_section if 0<x<=15]
        if in_section:return min(in_section)
    return min(vals) if vals else None


def score(job):
    title=job['title'].lower(); s=(job['title']+' '+job.get('description','')).lower(); loc=job.get('location','')
    points=34; reasons=[]; gaps=[]; matched=skill_terms(s)
    if re.search(r'\banalytics engineer|\bdata analytics engineer',title): points+=22;reasons.append('Analytics engineering target')
    elif re.search(r'\bdata analyst|\bbi analyst|\bproduct analyst',title): points+=24;reasons.append('Direct analyst-role match')
    elif re.search(r'\bbusiness intelligence|\breporting|\binsights',title): points+=20;reasons.append('BI and reporting alignment')
    elif re.search(r'\boperations analyst|\bstrategy and operations',title): points+=16;reasons.append('Operations analytics crossover')
    elif re.search(r'\bdata engineer',title): points+=11;reasons.append('Data integration and modeling background')
    elif re.search(r'\bdata scientist|\bdecision scientist',title): points+=9;reasons.append('Statistics and research background')
    elif re.search(r'\bfinancial|revenue|gtm',title): points+=14;reasons.append('Finance / Sales Ops analytics experience')
    if BAY.search(loc): points+=8;reasons.append('Bay Area location')
    elif not loc: gaps.append('Location not confirmed')
    for k,pts,why in [('SQL',9,'SQL at transaction scale'),('Python',8,'Python workflow automation'),('dbt',6,'dbt portfolio project'),('Dashboards',7,'Operational dashboards'),('Data modeling',5,'Dimensional data modeling'),('Automation',4,'Automation and pipelines'),('Finance',5,'Finance analytics and reconciliation'),('GTM',5,'Sales Ops / GTM partnership'),('Data quality',5,'Data validation and controls'),('R',2,'R modeling'),('Cloud',2,'Cloud migration exposure')]:
        if k in matched:
            points+=pts
            if len(reasons)<5: reasons.append(why)
    required=years_required(job.get('description',''))
    title_senior=bool(re.search(r'\b(senior|sr\.?|staff|principal|lead|manager|director)\b',title))
    if required is not None:
        if required>=5: points-=33;gaps.append(f'{required}+ years requested; about 1.5 years full-time experience')
        elif required>=4: points-=25;gaps.append(f'{required}+ years requested; experience gap')
        elif required>=3: points-=13;gaps.append(f'{required}+ years requested; experience gap')
        elif required==2: points-=6;gaps.append('2+ years requirement needs eligibility check')
    elif title_senior: gaps.append('Seniority requirements need verification')
    if title_senior:points-=15
    if re.search(r'\b(airflow|kafka|spark|java|scala|lookml|snowflake)\b',s,re.I):
        gaps.append('Verify unestablished platform/tool requirements')
    if re.search(r'\bsoftware engineer|backend engineer',title):points-=20;gaps.append('Software engineering tenure / backend depth')
    if re.search(r'\b(data engineer|engineer)',title) and not any(k in matched for k in ['SQL','Python','dbt','Data modeling']):gaps.append('Engineering tooling needs verification')
    if not job.get('description'):points=min(points,73);gaps.append('Job description not yet verified')
    points=max(8,min(97,points))
    # Experience gates keep keyword-rich senior postings below genuine early-career matches.
    if required is not None and required>=5:points=min(points,52)
    elif required is not None and required>=4:points=min(points,62)
    if title_senior:points=min(points,65)
    stretch=bool(required and required>=4 or title_senior)
    confidence='Indexed excerpt; verify JD' if job['source'] in ('LinkedIn','Built In','Greenhouse Google') else ('JD reviewed' if len(job.get('description',''))>180 else 'Limited details')
    return {**job,'score':points,'skills':matched,'reasons':reasons[:5], 'gaps':gaps[:4], 'years_required':required,'stretch':stretch,'confidence':confidence}


def jobright():
    content=get('https://raw.githubusercontent.com/jobright-ai/2026-Data-Analysis-New-Grad/master/README.md').text
    rows=[]; previous_company=''
    for raw in content.splitlines():
        if not raw.startswith('|') or ' | ' not in raw:continue
        parts=[x.strip() for x in raw.strip('|').split('|')]
        if len(parts)<5 or parts[0] in ('-----','Company'):continue
        cm=re.search(r'\[([^]]+)\]\(https?://[^)]+\)',parts[0]);jm=re.search(r'\[([^]]+)\]\((https?://[^)]+)\)',parts[1])
        company=cm.group(1) if cm else previous_company if parts[0].strip('* ') in ('↳','') else re.sub(r'[*]','',parts[0]);
        if company and company!='↳':previous_company=company
        if not jm:continue
        loc=parts[2];date_s=parts[4]
        posted=None
        mm=re.search(r'([A-Za-z]{3})\s+(\d{1,2})',date_s)
        if mm:
            try:
                d=datetime.strptime(f'{NOW.year} {mm.group(1)} {mm.group(2)}','%Y %b %d').replace(tzinfo=timezone.utc)
                if d > NOW+timedelta(days=1):d=d.replace(year=NOW.year-1)
                posted=d.isoformat()
            except ValueError:pass
        j=make_job(company,jm.group(1),jm.group(2),loc,'Jobright GitHub',posted_at=posted)
        if j and relevant(j):rows.append(j)
    return rows


def a16z_getro():
    html=get('https://jobs.a16z.com/jobs').text
    soup=BeautifulSoup(html,'html.parser'); tag=soup.find('script',id='__NEXT_DATA__')
    if not tag or not tag.string:raise ValueError('a16z Getro embedded network ID unavailable')
    props=json.loads(tag.string).get('props',{}).get('pageProps',{})
    network=props.get('network') or {}
    collection=network.get('id')
    if not collection:raise ValueError('a16z collection id absent')
    api=f'https://api.getro.com/api/v2/collections/{collection}/search/jobs'
    rows=[]
    for term in A16Z_TERMS:
        for page in range(3):
            response=SESS.post(api,json={'hitsPerPage':20,'page':page,'filters':{'page':page},'query':term},headers={'Referer':'https://jobs.a16z.com/','Accept':'application/json'},timeout=22)
            response.raise_for_status(); info=response.json().get('results',{}); postings=info.get('jobs',[])
            for item in postings:
                company=(item.get('organization') or {}).get('name') or item.get('organization_name') or 'Unknown'
                loc=', '.join(item.get('locations') or item.get('searchable_locations') or [])
                if item.get('work_mode')=='remote' and 'remote' not in loc.lower():loc+=', Remote US' if 'United States' in loc else ', Remote'
                j=make_job(company,item.get('title'),item.get('url'),loc,'a16z Portfolio',description=item.get('description') or item.get('summary') or '',posted_at=item.get('created_at'))
                if j and relevant(j):rows.append(j)
            if len(postings)<20:break
            time.sleep(.18)
    return rows


def a16z_html_fallback():
    """Limited fallback when the portfolio's search API cannot be read."""
    soup=BeautifulSoup(get('https://jobs.a16z.com/jobs').text,'html.parser')
    rows=[]
    for heading in soup.find_all(['h2','h3']):
        title=heading.get_text(' ',strip=True)
        if not TITLE.search(title) or NOT.search(title):continue
        parent=heading.parent
        surrounding=parent.get_text(' ',strip=True)[:500] if parent else ''
        links=(parent.find_all('a',href=True) if parent else [])
        link=next((a.get('href') for a in links if 'job' in (a.get('href','')+a.get_text(' ',strip=True)).lower()),None)
        if link and link.startswith('/'):link='https://jobs.a16z.com'+link
        company=surrounding.split(title)[0][-70:].strip() if title in surrounding else 'Portfolio company'
        j=make_job(company or 'Portfolio company',title,link,surrounding,'a16z Portfolio') if link else None
        if j and relevant(j):rows.append(j)
    return rows


def google_greenhouse():
    key=os.getenv('SERPER_API_KEY','').strip()
    if not key:raise RuntimeError('SERPER_API_KEY is not configured; use manual Google search link or add repository secret')
    rows=[]
    for query in SEARCH_QUERIES:
        response=SESS.post('https://google.serper.dev/search',json={'q':query,'num':20},headers={'X-API-KEY':key,'Content-Type':'application/json'},timeout=25)
        response.raise_for_status()
        for entry in response.json().get('organic',[]):
            link=entry.get('link','')
            if not re.search(r'(^|\.)job-boards\.greenhouse\.io$',urlparse(link).netloc,re.I):continue
            full_title=entry.get('title','').split(' | ')[0].split(' - Greenhouse')[0].strip()
            title=re.sub(r'^Job Application for\s+','',full_title,flags=re.I)
            snippet=entry.get('snippet','')
            # indexed snippets aren't authoritative for location or requirements
            loc='San Francisco / Bay Area (search match; verify)' if BAY.search(snippet+' '+query) else ''
            company=urlparse(link).path.split('/')[1] if len(urlparse(link).path.split('/'))>1 else 'Greenhouse listing'
            j=make_job(company.replace('-',' ').title(),title,link,loc,'Greenhouse Google',description=snippet)
            if j and relevant(j):rows.append(j)
        time.sleep(.18)
    return rows



def indexed_board(label, domain, path_prefix, queries):
    """Discover publicly indexed listings via the search API, not logged-in scraping."""
    key=os.getenv('SERPER_API_KEY','').strip()
    if not key:raise RuntimeError('SERPER_API_KEY not configured; use manual source link')
    rows=[]
    for query in queries:
        response=SESS.post('https://google.serper.dev/search',json={'q':query,'num':20},headers={'X-API-KEY':key,'Content-Type':'application/json'},timeout=25)
        response.raise_for_status()
        for entry in response.json().get('organic',[]):
            link=entry.get('link',''); p=urlparse(link)
            if not (p.hostname==domain or (p.hostname or '').endswith('.'+domain)) or not p.path.startswith(path_prefix):continue
            raw=entry.get('title','').strip()
            snippet=entry.get('snippet','')
            title=re.split(r'\s+\|\s+|\s+-\s+Built In',raw)[0]
            company='Unknown employer'
            if label=='LinkedIn':
                match=re.fullmatch(r'(.+?)\s+hiring\s+(.+?)(?:\s+in\s+.+)?',title,re.I)
                if match:company,title=match.groups()
                elif ' at ' in title:title,company=title.rsplit(' at ',1)
            elif ' - ' in title:title,company=title.rsplit(' - ',1)
            elif ' at ' in title:title,company=title.rsplit(' at ',1)
            location_match=BAY.search(raw+' '+snippet)
            if not location_match:continue
            loc=location_match.group(0)+' (indexed; verify)'
            link=urlunparse((p.scheme,p.netloc,p.path,'','',''))
            j=make_job(company,title,link,loc,label,description=snippet)
            if j and relevant(j):rows.append(j)
        time.sleep(.2)
    return rows


def linkedin():
    return indexed_board('LinkedIn','linkedin.com','/jobs/view/',[
        'site:linkedin.com/jobs/view/ ("data analyst" OR "product analyst") ("San Francisco" OR "Bay Area")',
        'site:linkedin.com/jobs/view/ ("analytics engineer" OR "business intelligence analyst") ("San Francisco" OR "Bay Area")',
        'site:linkedin.com/jobs/view/ ("data engineer" OR "operations analyst") ("San Francisco" OR "Bay Area")'
    ])


def builtinsf():
    return indexed_board('Built In','builtinsf.com','/job/',[
        'site:builtinsf.com/job/ ("data analyst" OR "product analyst") ("San Francisco" OR "Bay Area")',
        'site:builtinsf.com/job/ ("analytics engineer" OR "business intelligence") ("San Francisco" OR "Bay Area")',
        'site:builtinsf.com/job/ ("data engineer" OR "operations analyst") ("San Francisco" OR "Bay Area")'
    ])


def initial():
    """Source pages manually inspected on 2026-12-02. Only used if feed has never run."""
    raw=[
      ('Together AI','GTM Data Analytics Engineer','https://job-boards.greenhouse.io/togetherai/jobs/5309022007','San Francisco','SQL dashboards dbt Python GTM Finance Product; 1-3 years of experience. Snowflake and Hex or Metabase helpful.','2026-12-02'),
      ('Emendata','Data Analyst','https://job-boards.greenhouse.io/emendata/jobs/4164352003','San Francisco','End-to-end analytical projects, cleaning linking structuring data, Python SQL R statistics. Open to new graduates.','2026-12-02'),
      ('Planet','Data Analyst - Cloud Financial Operations','https://job-boards.greenhouse.io/planetlabs/jobs/8255987','San Francisco','SQL Python dbt Git data pipelines self-service dashboards financial analysis cloud spending. Requires 4+ years of relevant experience.','2026-12-02'),
      ('Highnote','Data Analyst','https://job-boards.greenhouse.io/highnote/jobs/8208218003','San Francisco','5+ years in data analysis reporting in payments. Expert SQL, reconciliation, dashboards, Python, finance and automation.','2026-12-02'),
      ('Pave','Analytics Engineer','https://job-boards.greenhouse.io/paveakatroveinformationtechnologies/jobs/4717124005','San Francisco','4+ years of data analytics engineering, dbt, Airflow, data modeling and quality monitoring.','2026-12-02'),
    ]
    return [make_job(c,t,u,l,'Greenhouse verified',d) for c,t,u,l,d,_ in raw]


def main():
    existing={};old={}
    if OUTPUT.exists():
        try:
            old=json.loads(OUTPUT.read_text(encoding='utf-8'))
            existing={j['id']:j for j in old.get('jobs',[]) if 'id' in j}
        except (OSError,ValueError): pass
    sources={}; all_rows=[]
    for label,fn in [('Jobright GitHub',jobright),('a16z Portfolio',a16z_getro),('Greenhouse Google',google_greenhouse),('LinkedIn',linkedin),('Built In',builtinsf)]:
        try:
            items=fn();sources[label]={'status':'ok','count':len(items)};all_rows.extend(items)
            print(f'{label}: {len(items)} matched')
        except Exception as exc:
            if label=='a16z Portfolio':
                try:
                    items=a16z_html_fallback();all_rows.extend(items)
                    sources[label]={'status':'partial','message':str(exc)[:180]+'; HTML fallback only','count':len(items)}
                    continue
                except Exception:pass
            sources[label]={'status':'error' if label!='Greenhouse Google' else 'unavailable','message':str(exc)[:200],'count':0}
            print(f'{label}: {exc}')
    # Preserve curated first-run examples. Thereafter normal scans supersede overlapping entries.
    if not existing:all_rows.extend(initial())
    merged={}
    for j in all_rows:
        if not j:continue
        prior=existing.get(j['id'])
        if prior:
            j['first_seen']=prior.get('first_seen') or NOW.isoformat()
            if not j.get('description'):j['description']=prior.get('description','')
            if not j.get('posted_at'):j['posted_at']=prior.get('posted_at')
        else:j['first_seen']=NOW.isoformat()
        merged[j['id']]=j
    expiry=NOW-timedelta(days=45)
    for id,oldrow in existing.items():
        if id in merged:continue
        first=date_iso(oldrow.get('first_seen'))
        if not first or datetime.fromisoformat(first)<expiry:continue
        if oldrow.get('source') in sources and sources[oldrow['source']]['status']=='ok':
            continue # removed by a successful scan
        merged[id]=oldrow
    final=[score(x) for x in merged.values() if relevant(x)]
    # Role match overrides location-only filtering only after source explicitly supplies location.
    final.sort(key=lambda j:(j['score'],j.get('first_seen','')),reverse=True)
    final=final[:220]
    payload={'checked_at':NOW.isoformat(),'sources':sources,'jobs':final,'ranking_version':'heuristic-1.0','scope':'Bay Area and U.S.-remote analytics; not exhaustive'}
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    OUTPUT.write_text(json.dumps(payload,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('Saved',len(final),'jobs to',OUTPUT)


if __name__=='__main__':main()
,title,re.I)
                if match:company,title=match.groups()
                elif ' at ' in title:title,company=title.rsplit(' at ',1)
            elif ' - ' in title:title,company=title.rsplit(' - ',1)
            elif ' at ' in title:title,company=title.rsplit(' at ',1)
            # Require location evidence in the indexed result, not merely the query.
            location_match=BAY.search(raw+' '+snippet)
            if not location_match:continue
            loc=location_match.group(0)+' (indexed; verify)'
            link=urlunparse((p.scheme,p.netloc,p.path,'','',''))
            j=make_job(company,title,link,loc,label,description=snippet)
            if j and relevant(j):rows.append(j)
        time.sleep(.2)
    return rows


def linkedin():
    return indexed_board('LinkedIn','linkedin.com','/jobs/view/',[
        'site:linkedin.com/jobs/view/ ("data analyst" OR "product analyst") ("San Francisco" OR "Bay Area")',
        'site:linkedin.com/jobs/view/ ("analytics engineer" OR "business intelligence analyst") ("San Francisco" OR "Bay Area")',
        'site:linkedin.com/jobs/view/ ("data engineer" OR "operations analyst") ("San Francisco" OR "Bay Area")'
    ])


def builtinsf():
    return indexed_board('Built In','builtinsf.com','/job/',[
        'site:builtinsf.com/job/ ("data analyst" OR "product analyst") ("San Francisco" OR "Bay Area")',
        'site:builtinsf.com/job/ ("analytics engineer" OR "business intelligence") ("San Francisco" OR "Bay Area")',
        'site:builtinsf.com/job/ ("data engineer" OR "operations analyst") ("San Francisco" OR "Bay Area")'
    ])


def initial():
    """Source pages manually inspected on 2026-12-02. Only used if feed has never run."""
    raw=[
      ('Together AI','GTM Data Analytics Engineer','https://job-boards.greenhouse.io/togetherai/jobs/5309022007','San Francisco','SQL dashboards dbt Python GTM Finance Product; 1-3 years of experience. Snowflake and Hex or Metabase helpful.','2026-12-02'),
      ('Emendata','Data Analyst','https://job-boards.greenhouse.io/emendata/jobs/4164352003','San Francisco','End-to-end analytical projects, cleaning linking structuring data, Python SQL R statistics. Open to new graduates.','2026-12-02'),
      ('Planet','Data Analyst - Cloud Financial Operations','https://job-boards.greenhouse.io/planetlabs/jobs/8255987','San Francisco','SQL Python dbt Git data pipelines self-service dashboards financial analysis cloud spending. Requires 4+ years of relevant experience.','2026-12-02'),
      ('Highnote','Data Analyst','https://job-boards.greenhouse.io/highnote/jobs/8208218003','San Francisco','5+ years in data analysis reporting in payments. Expert SQL, reconciliation, dashboards, Python, finance and automation.','2026-12-02'),
      ('Pave','Analytics Engineer','https://job-boards.greenhouse.io/paveakatroveinformationtechnologies/jobs/4717124005','San Francisco','4+ years of data analytics engineering, dbt, Airflow, data modeling and quality monitoring.','2026-12-02'),
    ]
    return [make_job(c,t,u,l,'Greenhouse verified',d) for c,t,u,l,d,_ in raw]


def main():
    existing={};old={}
    if OUTPUT.exists():
        try:
            old=json.loads(OUTPUT.read_text(encoding='utf-8'))
            existing={j['id']:j for j in old.get('jobs',[]) if 'id' in j}
        except (OSError,ValueError): pass
    sources={}; all_rows=[]
    for label,fn in [('Jobright GitHub',jobright),('a16z Portfolio',a16z_getro),('Greenhouse Google',google_greenhouse)]:
        try:
            items=fn();sources[label]={'status':'ok','count':len(items)};all_rows.extend(items)
            print(f'{label}: {len(items)} matched')
        except Exception as exc:
            if label=='a16z Portfolio':
                try:
                    items=a16z_html_fallback();all_rows.extend(items)
                    sources[label]={'status':'partial','message':str(exc)[:180]+'; HTML fallback only','count':len(items)}
                    continue
                except Exception:pass
            sources[label]={'status':'error' if label!='Greenhouse Google' else 'unavailable','message':str(exc)[:200],'count':0}
            print(f'{label}: {exc}')
    # Preserve curated first-run examples. Thereafter normal scans supersede overlapping entries.
    if not existing:all_rows.extend(initial())
    merged={}
    for j in all_rows:
        if not j:continue
        prior=existing.get(j['id'])
        if prior:
            j['first_seen']=prior.get('first_seen') or NOW.isoformat()
            if not j.get('description'):j['description']=prior.get('description','')
            if not j.get('posted_at'):j['posted_at']=prior.get('posted_at')
        else:j['first_seen']=NOW.isoformat()
        merged[j['id']]=j
    expiry=NOW-timedelta(days=45)
    for id,oldrow in existing.items():
        if id in merged:continue
        first=date_iso(oldrow.get('first_seen'))
        if not first or datetime.fromisoformat(first)<expiry:continue
        if oldrow.get('source') in sources and sources[oldrow['source']]['status']=='ok':
            continue # removed by a successful scan
        merged[id]=oldrow
    final=[score(x) for x in merged.values() if relevant(x)]
    # Role match overrides location-only filtering only after source explicitly supplies location.
    final.sort(key=lambda j:(j['score'],j.get('first_seen','')),reverse=True)
    final=final[:220]
    payload={'checked_at':NOW.isoformat(),'sources':sources,'jobs':final,'ranking_version':'heuristic-1.0','scope':'Bay Area and U.S.-remote analytics; not exhaustive'}
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    OUTPUT.write_text(json.dumps(payload,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('Saved',len(final),'jobs to',OUTPUT)


if __name__=='__main__':main()
