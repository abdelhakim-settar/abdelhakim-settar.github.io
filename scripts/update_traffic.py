"""Refresh public country visit totals; no API credential or personal data required."""
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import argparse
import json
import re

ORIGIN = 'https://abdelhakim-settar.goatcounter.com'
START = '2026-11-17'

def fetch(url):
    with urlopen(Request(url, headers={'User-Agent': 'Settar-site-public-statistics/1.0'}), timeout=30) as response:
        return response.read()

class Countries(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows=[]; self.row=None; self.depth=0; self.count_depth=None; self.label_depth=None
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag in ['div','span','a']:self.depth+=1
        if tag=='div' and 'data-key' in attrs:
            code=attrs['data-key']
            if not re.fullmatch(r'[A-Z]{2}|',code):raise ValueError('Unexpected country code')
            self.row={'country':code,'name':'','count':None,'depth':self.depth}
        if self.row and tag=='span':
            classes=attrs.get('class','').split()
            if 'col-count' in classes and 'col-perc' not in classes:self.count_depth=self.depth
            if 'cutoff' in classes:self.label_depth=self.depth
    def handle_data(self, text):
        if self.row:
            if self.count_depth is not None:
                digits=re.sub(r'[\s,\u00a0\u202f]','',text)
                if digits:
                    if not digits.isdigit():raise ValueError('Invalid visit count')
                    self.row['count']=int(digits)
            if self.label_depth is not None:self.row['name']+=text.strip()
    def handle_endtag(self,tag):
        if self.row and tag=='div' and self.depth==self.row['depth']:
            row=self.row.copy();row.pop('depth')
            if row['count'] is None:raise ValueError('Missing country count')
            self.rows.append(row);self.row=None
        if self.count_depth==self.depth:self.count_depth=None
        if self.label_depth==self.depth:self.label_depth=None
        if tag in ['div','span','a']:self.depth-=1

def update(root, end):
    html=fetch(ORIGIN+'/').decode('utf-8')
    settings=re.search(r'<span id="js-settings"[^>]*>(.*?)</span>',html,re.S)
    if not settings:raise ValueError('Public dashboard configuration unavailable')
    widgets=json.loads(unescape(settings[1]))['widgets']
    index=next(i for i,w in enumerate(widgets) if w['n']=='locations')
    countries=[]
    for _ in range(45):
        # A positive denominator is required for GoatCounter to render rows.
        query=urlencode({'widget':index,'period-start':START,'period-end':end,'total':1,'offset':len(countries)})
        result=json.loads(fetch(ORIGIN+'/load-widget?'+query))
        parser=Countries();parser.feed(result['html'])
        if result.get('more') and not parser.rows:raise ValueError('Country pagination made no progress')
        countries.extend(parser.rows)
        if not result.get('more'):break
    else:raise ValueError('Country pagination limit exceeded')
    if len({c['country'] for c in countries})!=len(countries):raise ValueError('Duplicate country rows')
    if not countries:raise ValueError('No public country data; preserving the previous snapshot')
    countries=[c for c in countries if c['count']>0]
    for country in countries:
        if not country['country']:continue
        flag=root/'flags'/(country['country'].lower()+'.svg')
        if not flag.exists():
            raw=fetch('https://flagcdn.com/'+country['country'].lower()+'.svg')
            if b'<svg' not in raw or len(raw)>500_000:raise ValueError('Invalid flag asset')
            flag.parent.mkdir(parents=True,exist_ok=True);flag.write_bytes(raw)
    snapshot={'source':ORIGIN,'start':START,'end':end,'updated_at':datetime.now(timezone.utc).isoformat(),
              'total':sum(c['count'] for c in countries),'countries':countries,
              'note':'Country aggregates of GoatCounter visits across all site pages; not a count of distinct people. Flags: flagcdn.com / Flagpedia, based on Wikimedia Commons.'}
    (root/'traffic-countries.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f"Updated {len(countries)} countries, {snapshot['total']} visits through {end}.")

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--end',default=datetime.now(timezone.utc).date().isoformat())
    args=parser.parse_args();update(args.root,args.end)
