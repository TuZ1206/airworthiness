"""Behavioral tests for the Pages adapter without a backend or DOM library."""
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / 'src/airworthiness/web/static'


class StaticFrontendTests(unittest.TestCase):
    def run_js(self, check):
        path = STATIC / 'hall-static.js'
        self.assertTrue(path.is_file(), 'Static browser adapter is not implemented')
        runner = r"""
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const context={URL,URLSearchParams,Map,Set,AbortController,DOMException,Response,Blob,
 DecompressionStream,TextDecoder,setTimeout,clearTimeout};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8').replace(/^export .*;$/gm,''),context);
"""
        result = subprocess.run([shutil.which('node'), '-e', runner + check, str(path)],
                                capture_output=True, text=True, encoding='utf-8', timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_quality_offers_manual_archive_links_only_on_pages(self):
        self.run_js(r"""
const source=fs.readFileSync(process.argv[1].replace('hall-static.js','hall-quality.js'),'utf8');
const el=(tag,attrs,...children)=>({tag,attrs,children:children.flat().filter(Boolean)});
const walk=node=>typeof node==='object'?[node,...node.children.flatMap(walk)]:[node];
Object.assign(context, {el,sectionHeading:(title,detail)=>el('h2',{},title,detail),staticMode:false,
  fetch:()=>assert.fail('An archive must not be fetched automatically')});
vm.runInContext(source.replace(/^import .*;\r?$/gm,'').replace(/^export .*;\r?$/gm,''),context);
assert.equal(context.originalsArchive(),null);
context.staticMode=true;
const nodes=walk(context.originalsArchive());
const labels=nodes.filter(n=>typeof n==='string').join(' ');
for (const label of ['2026-12-20','87 份','85.4 MB','核对目录']) assert.ok(labels.includes(label),label);
const links=nodes.filter(n=>n.tag==='a').map(n=>n.attrs);
assert.deepEqual(links.map(a=>a.href),[
  'https://github.com/TuZ1206/airworthiness/releases/download/verified-originals-20261220/official-pdfs-20261220.zip',
  'https://github.com/TuZ1206/airworthiness/releases/tag/verified-originals-20261220']);
for(const attrs of links){
  assert.equal(attrs.target,'_blank'); assert.match(attrs.rel,/noopener/);
  assert.match(attrs.rel,/noreferrer/); assert.equal(attrs['data-route'],undefined);
}
""")

    def test_base_paths_directory_routes_and_queries_are_preserved(self):
        self.run_js(r"""
assert.equal(context.prefixPath('/chapters/ch03?source=CH03-S001#reading-clause-1','/airworthiness',true),
 '/airworthiness/chapters/ch03/?source=CH03-S001#reading-clause-1');
assert.equal(context.prefixPath('/airworthiness/quality/','/airworthiness',true),'/airworthiness/quality/');
assert.equal(context.prefixPath('/?q=材料#resources','/airworthiness',true),'/airworthiness/?q=材料#resources');
assert.equal(context.prefixPath('/chapters/ch03?source=X','',false),'/chapters/ch03?source=X');
assert.equal(context.prefixPath('#reading-page-1','/airworthiness',true),'#reading-page-1');
assert.equal(context.unprefixPath('/airworthiness/chapters/ch03/','/airworthiness'),'/chapters/ch03/');
assert.equal(context.unprefixPath('/airworthiness/','/airworthiness'),'/');
assert.equal(context.unprefixPath('/airworthiness/index.html','/airworthiness'),'/');
assert.equal(context.unprefixPath('/airworthiness/quality/index.html','/airworthiness'),'/quality/');
assert.equal(context.unprefixPath('/airworthiness/chapters/ch05/index.html','/airworthiness'),'/chapters/ch05/');
assert.equal(context.unprefixPath('/airworthiness-evil/','/airworthiness'),null);
assert.equal(context.unprefixPath('/quality','/airworthiness'),null);
""")

    def test_literal_chinese_search_filters_snippets_and_pagination(self):
        self.run_js(r"""
const rows=[
 {source_id:'CH02-S001',chapter_id:'ch02',title:'其他',document_code:'CCAR-25',content_kind:'extracted',document_status:'effective',snippet:'旧摘要'},
 {source_id:'CH01-S001',chapter_id:'ch01',title:'材料标准',document_code:'GB-1',content_kind:'fulltext',document_status:'effective',snippet:'第一份'},
 {source_id:'CH01-S002',chapter_id:'ch01',title:'旧标准',document_code:'GB-2',content_kind:'metadata',document_status:'abolished',snippet:'登记'}];
const entries=[
 {source_id:'CH02-S001',search_text:'其他ccar-25中文复合材料疲劳'.repeat(8),plain:'很长的前文'.repeat(30)+'复合材料疲劳%*引号"'},
 {source_id:'CH01-S001',search_text:'材料标准gb-1复合材料',plain:'正文复合材料'},
 {source_id:'CH01-S002',search_text:'旧标准gb-2登记',plain:'登记'}];
const search=q=>context.searchResources(rows,entries,new URLSearchParams(q));
let result=search('q=复合 材料&page_size=1');
assert.equal(result.total,2); assert.equal(result.pages,2); assert.equal(result.items[0].source_id,'CH01-S001');
result=search('q=复合材料&page_size=1&page=999');
assert.equal(result.page,2); assert.ok(result.items[0].snippet.includes('复合材料')); assert.ok(result.items[0].snippet.startsWith('…'));
assert.equal(search('q=ccar-25').total,1);
assert.equal(search('q=复合材料&chapter=ch02&content_kind=extracted&status=effective').total,1);
assert.equal(search('q=%22%20OR%201=1%20--').total,0);
assert.equal(search('q=<script>').total,0);
assert.equal(search('status=abolished').total,1);
assert.equal(context.searchResources(rows,[],new URLSearchParams()).total,3);
assert.equal(search('page_size=2').items[1].source_id,'CH02-S001');
assert.equal(search('page_size=2&page=2').items[0].source_id,'CH01-S002');
assert.throws(()=>context.searchResources(rows,[],new URLSearchParams('q=正文')),/index/i);
""")

    def test_invalid_filters_and_query_are_actionable(self):
        self.run_js(r"""
for(const query of ['chapter=ch99','status=bad','content_kind=bad','page=oops','page_size=1e2','q=abc%00def','q='+ 'a'.repeat(201)]) {
 assert.throws(()=>context.searchResources([],[],new URLSearchParams(query)),e=>e.status===400 && e.userMessage.length>0,query);
}
assert.equal(context.searchResources([],[],new URLSearchParams('page=-2&page_size=0')).page,1);
""")

    def test_requests_use_fixed_paths_gzip_and_metadata_only_for_empty_search(self):
        self.run_js(r"""
(async()=>{
 const calls=[], payload={items:[{source_id:'CH01-S001',chapter_id:'ch01',title:'甲',document_code:'A',snippet:'甲'}]};
 context.fetch=async(url,options)=>{
  calls.push(url); assert.ok(options.signal);
  if(url.endsWith('.gz')) return new Response('not found',{status:404});
  return new Response(JSON.stringify(payload),{status:200});
 };
 const signal=new AbortController().signal;
 let result=await context.staticRequest('/api/resources?page=1','/airworthiness',signal);
 assert.equal(result.total,1);
 assert.ok(calls.every(x=>x.startsWith('/airworthiness/data/resources.json')));
 const before=calls.length;
 await context.staticRequest('/api/resources?page=1','/airworthiness',signal);
 assert.equal(calls.length,before);
 for(const path of ['/api/documents/../../secret','https://evil.test/x','/api/documents/CH01-S001/original','/api/chapters/ch99']) {
  await assert.rejects(context.staticRequest(path,'/airworthiness',signal),e=>e.status===404);
 }
 assert.equal(calls.length,before);
 const aborted=new AbortController(); aborted.abort();
 await assert.rejects(context.staticRequest('/api/resources','/airworthiness',aborted.signal),e=>e.name==='AbortError');
})().catch(e=>{console.error(e);process.exitCode=1;});
""")

    def test_knowledge_map_snapshot_never_exposes_missing_or_unapproved_nodes(self):
        self.run_js(r"""
(async()=>{
 const calls=[];
 context.fetch=async(url)=>{
  calls.push(url);
  if(url.endsWith('.gz')) return new Response('not found',{status:404});
  return new Response(JSON.stringify({knowledge_map:{chapter_id:'ch01',available:false,message:'暂无已审核内容'}}),{status:200});
 };
 const signal=new AbortController().signal;
 const map=await context.staticRequest('/api/chapters/ch01/knowledge-map','/airworthiness',signal);
 assert.equal(map.available,false); assert.equal(map.chapter_id,'ch01');
 await assert.rejects(context.staticRequest('/api/knowledge-nodes/KM-CH01-N001','/airworthiness',signal),e=>e.status===404);
 assert.ok(calls.every(url=>url.includes('/data/chapters/ch01.json')));
})().catch(e=>{console.error(e);process.exitCode=1;});
""")

    def test_search_previews_metadata_then_returns_all_text_matches(self):
        self.run_js(r"""
(async()=>{
 const rows=[{source_id:'CH01-S001',title:'其他',document_code:'A',chapter_id:'ch01'},
             {source_id:'CH02-S001',title:'材料',document_code:'B',chapter_id:'ch02'}];
 let loaded=0; const events=[];
 context.fetch=async(url)=>{
  if(url.includes('/resources.json')) return new Response(JSON.stringify({items:rows}));
  loaded++;
  const row=rows.find(row=>url.includes(row.chapter_id));
  return new Response(JSON.stringify([{source_id:row.source_id,search_text:'材料',plain:'材料'}]));
 };
 const result=await context.staticRequest('/api/resources?q=材料','/base',new AbortController().signal,
   event=>events.push([loaded,event.loaded,event.total,event.preview.map(x=>x.source_id).join()]));
 assert.deepEqual(events, [[0,0,2,'CH02-S001'],[2,2,2,'CH02-S001']]);
 assert.equal(result.total,2);
})().catch(e=>{console.error(e);process.exitCode=1;});
""")

    def test_compact_search_reuses_bodies_and_loads_only_selected_packs(self):
        self.run_js(r"""
(async()=>{
 const {gzipSync}=require('node:zlib');
 const pack='0123456789abcdef', other='fedcba9876543210';
 const rows=[
   {source_id:'CH01-S001',chapter_id:'ch01',title:'新标准',document_code:'AP-11R2',document_status:'effective',search_pack:pack},
   {source_id:'CH02-S001',chapter_id:'ch02',title:'旧标准',document_code:'AP-11R1',document_status:'abolished',search_pack:pack},
   {source_id:'CH03-S001',chapter_id:'ch03',title:'别项',document_code:'X',document_status:'effective',search_pack:other}];
 const first='/nested/hall/data/search/pack-'+pack+'.json.gz';
 const second='/nested/hall/data/search/pack-'+other+'.json.gz';
 const payloads={
   '/nested/hall/data/resources.json.gz':{items:rows},
   [first]:[{ids:['CH01-S001','CH02-S001'],body:'## 条 款\n\nAbC 复合\n材 料'}],
   [second]:[{ids:['CH03-S001'],body:'### 第二条\n\n其他正文'}]};
 const calls=[];
 context.fetch=async url=>{
   calls.push(url);
   assert.ok(Object.hasOwn(payloads,url),url);
   return new Response(gzipSync(JSON.stringify(payloads[url])));
 };
 const search=q=>context.staticRequest('/api/resources?'+q,'/nested/hall',new AbortController().signal);
 assert.equal((await search('chapter=ch01')).total,1);
 assert.equal(calls.length,1);
 const selected=await search('q=复合材料&chapter=ch01');
 assert.equal(selected.total,1);
 assert.equal(selected.items[0].snippet,'条款AbC复合材料');
 assert.deepEqual(calls,['/nested/hall/data/resources.json.gz',first]);
 assert.equal((await search('q=复合材料&status=abolished')).items[0].source_id,'CH02-S001');
 assert.equal(calls.length,2);
 const all=await search('q=abc复合材料');
 assert.equal(all.total,2);
 assert.equal(all.items[0].source_id,'CH01-S001');
 assert.equal((await search('q=旧标准')).total,1);
 assert.equal((await search('q=旧标准')).items[0].source_id,'CH02-S001');
 assert.equal((await search('q=AP-11r2')).total,1);
 assert.equal((await search('q=AP-11r2')).items[0].source_id,'CH01-S001');
 assert.equal((await search('q=其他正文')).items[0].source_id,'CH03-S001');
 assert.deepEqual(calls,['/nested/hall/data/resources.json.gz',first,second]);
 // A cold query for both registrations must not start duplicate parallel fetches.
 let coldRequests=0;
 context.fetch=async url=>{
   if(url.includes('/resources.json')) return new Response(JSON.stringify({items:rows.slice(0,2)}));
   coldRequests++;
   assert.equal(url,'/cold/data/search/pack-'+pack+'.json.gz');
   return new Response(JSON.stringify(payloads[first]));
 };
 const cold=await context.staticRequest('/api/resources?q=复合材料','/cold',new AbortController().signal);
 assert.equal(cold.total,2);
 assert.equal(coldRequests,1);
})().catch(e=>{console.error(e);process.exitCode=1;});
""")

    def test_bad_compact_indexes_cannot_yield_partial_search_results(self):
        self.run_js(r"""
(async()=>{
 const a='CH01-S001',b='CH01-S002',pack='0123456789abcdef';
 let serial=0;
 async function reject(key,payload,invalidName=false){
   const base='/bad'+(++serial), calls=[];
   context.fetch=async url=>{
     calls.push(url);
     if(url.includes('/resources.json')) return new Response(JSON.stringify({items:[a,b].map(source_id=>
       ({source_id,chapter_id:'ch01',title:'材料',document_code:'GB',search_pack:key}))}));
     if(payload===null) return new Response('Unavailable',{status:503});
     return new Response(JSON.stringify(payload));
   };
   await assert.rejects(context.staticRequest('/api/resources?q=材料',base,new AbortController().signal));
   if(invalidName) assert.ok(calls.every(url=>url.startsWith(base+'/data/resources.json')),calls.join());
 }
 for(const bad of ['../chapter','0123456789abcdeF','abc','0123456789abcdef0','',42]){
   await reject(bad,[{ids:[a,b],body:'正文'}],true);
 }
 for(const payload of [null,{},[],[{ids:[a],body:'材料'}],
   [{ids:[a,b],body:'材料'},{ids:[a],body:'另一条'}],
   [{ids:[a,a,b],body:'材料'}],[{ids:[a,b],body:17}],[{ids:a,body:'材料'}]]){
   await reject(pack,payload);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
""")

    def test_legacy_catalog_still_uses_chapter_indexes_without_pack_names(self):
        self.run_js(r"""
(async()=>{
 const calls=[];
 const legacy={source_id:'CH02-S005',chapter_id:'ch02',title:'原版资料',document_code:'GB'};
 context.fetch=async url=>{
   calls.push(url);
   const data=url.includes('/resources.json') ? {items:[legacy]} :
     [{source_id:legacy.source_id,search_text:'原版资料gb材料试验',plain:'材料试验'}];
   return new Response(JSON.stringify(data));
 };
 const result=await context.staticRequest('/api/resources?q=材料','/legacy',new AbortController().signal);
 assert.equal(result.items[0].snippet,'材料试验');
 assert.deepEqual(calls,['/legacy/data/resources.json.gz','/legacy/data/search/ch02.json.gz']);
})().catch(e=>{console.error(e);process.exitCode=1;});
""")

    def test_knowledge_node_preserves_canonical_review_evidence(self):
        self.run_js(r"""
(async()=>{
 const ref={source_id:'CH03-S002',canonical_id:'canonical-fixture',source_locator:'page-3'};
 const node={knowledge_node_id:'KM-CH03-N001',source_refs:[ref]};
 context.fetch=async(url)=>{
  assert.ok(url.includes('chapters/ch03.json'));
  return new Response(JSON.stringify({knowledge_map:{available:true,nodes:[node],relations:[]}}));
 };
 const result=await context.staticRequest('/api/knowledge-nodes/KM-CH03-N001','/base',new AbortController().signal);
 assert.deepEqual({...result.question_context.allowed_sources[0]},ref);
})().catch(e=>{console.error(e);process.exitCode=1;});
""")

    def test_gzip_bytes_decode_and_failed_shards_are_not_partial_results(self):
        self.run_js(r"""
(async()=>{
 const {gzipSync}=require('node:zlib');
 let failures=0;
 context.fetch=async(url)=>{
  if(url.includes('/resources.json')) return new Response(gzipSync(JSON.stringify({items:[
   {source_id:'CH01-S001',chapter_id:'ch01',title:'甲'}, {source_id:'CH02-S001',chapter_id:'ch02',title:'乙'}]})));
  if(url.includes('/search/ch01.json')) return new Response(gzipSync(JSON.stringify([{source_id:'CH01-S001',search_text:'材料',plain:'材料'}])));
  failures++; return new Response('unavailable',{status:503});
 };
 await assert.rejects(context.staticRequest('/api/resources?q=材料','/test',new AbortController().signal));
 assert.ok(failures>0);
})().catch(e=>{console.error(e);process.exitCode=1;});
""")


if __name__ == '__main__':
    unittest.main()
