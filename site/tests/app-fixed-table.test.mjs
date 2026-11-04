// Actual generated-app snapshots through the mounted shared table renderer.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {initial,step,view} from '../public/zenoui/app-state.js';
import {presentationView} from '../public/zenoui/ui-view.js';
import {documentFrom,moduleLoader} from './browser-fixture.mjs';

const report=JSON.parse(await readFile(process.argv[2],'utf8'));
const fixture=JSON.parse(await readFile(new URL('../../test-data/app-journeys/library-limits.json',import.meta.url),'utf8'));
const app=report.bundle.description;
assert.equal(app.format,'zenoui/app-description/3');
assert.equal(report.delivered,0);
assert.equal(report.observations.length,fixture.steps.filter(s=>s.class==='Accept').length);
let tablePath;
function walk(node,path='$'){
 if(node.idiom==='table-list'){assert.equal(tablePath,undefined);tablePath=path;}
 (node.children??[]).forEach((child,i)=>walk(child,`${path}.${i}`));
}
walk(app.presentation.ast);
assert.ok(tablePath,'the generated presentation contains one table');
for(const observation of report.observations){
 const expected=fixture.steps[observation.step];
 assert.equal(expected.class,'Accept');
 assert.deepEqual(observation.snapshot.values,expected.state);
 assert.deepEqual(observation.result.post,expected.post);
 let state=initial(app,observation.principal);
 state=step(state,{type:'Snapshot',values:observation.snapshot.values,revision:observation.snapshot.revision}).state;
 const rendered=presentationView(app,view(state),{server:true});
 const entries=rendered.nodes[tablePath].entries;
 assert.deepEqual(entries.map(e=>e.index),[0,1,2,3,4,5]);
 assert.deepEqual(entries.map(e=>e.value),expected.state.slice(0,6).map(v=>`${v} member`));
 // Mount the shipped renderer, using the actual native state rather than a
 // diagnostic descriptor. DOM-fixture evidence, not Chrome/viewport evidence.
 const doc=documentFrom('<div id="app"></div>'),root=doc.getElementById('app');
 const loader=moduleLoader({document:doc,innerWidth:390,addEventListener:()=>{}});
 const module=await loader.evaluate('https://zenoui.test/ZenoFCIS/zenoui/ui-renderer.js');
 const mounted=module.namespace.buildTree(app.presentation.ast,rendered,{});
 root.append(mounted.element);mounted.update(rendered);
 const rows=root.querySelectorAll('.zu-table-entry');
 assert.equal(rows.length,6);
 assert.deepEqual(rows.map(row=>row.querySelector('.zu-value').textContent),entries.map(e=>e.value));
 assert.deepEqual(rows.map(row=>row.querySelector('.zu-table-label').textContent),entries.map(e=>e.label));
 for(const entry of entries)assert.equal(entry.label,app.fields[entry.index].label);
}
console.log('fixed table: six exact rows and authored successors retained through native snapshots and presentation');
