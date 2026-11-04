import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
class Element {
  constructor(){this.children=[];this.value='';this.disabled=false;}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;}
  querySelectorAll(){return this.children.flatMap(c=>c.children).filter(c=>c.name);}
}
const ids=Object.fromEntries(['sign-in','credential','fields','command','status','result','commit','retry','map','key-field','browse','page-items','page-bytes','records','next-page','page-status'].map(n=>[n,new Element()]));
ids.credential.value='ab'.repeat(32); ids.map.value='115';ids['key-field'].value='copy';ids['page-items'].value='1';ids['page-bytes'].value='4096';
const calls=[];let revision='3';
const context=vm.createContext({document:{getElementById:id=>ids[id],createElement:()=>new Element()},TextEncoder,Uint8Array,DataView,crypto:{getRandomValues:b=>b.fill(9)},fetch:async(route,{body})=>{
  calls.push({route,body});
  let reply;
  if(route==='/state') reply={contract:'11'.repeat(32),revision,interface:{maps:[{id:115}],fields:[{name:'copy',source:'command',domain:{kind:'key'}}]}};
  if(route==='/page') reply={revision:'3',entries:[{key:'01'.repeat(32),record:'0000'}],next:'cursor'};
  if(route==='/preview') return {ok:false,status:409,text:async()=> 'Conflict'};
  return {ok:true,text:async()=>JSON.stringify(reply)};
}});
vm.runInContext(fs.readFileSync(new URL('../crates/zeno-fcis-cli/collection-app/form.js',import.meta.url),'utf8'),context);
await ids['sign-in'].onsubmit({preventDefault(){}});
await ids.browse.onsubmit({preventDefault(){}});
assert.equal(ids.records.children.length,1);
assert.equal(ids.records.children[0].children[0].textContent,'01'.repeat(32));
ids.records.children[0].children[2].children[0].onclick();
assert.equal(ids.fields.querySelectorAll()[0].value,'01'.repeat(32));
revision='4';
await ids.command.onsubmit({preventDefault(){}});
const preview=calls.find(c=>c.route==='/preview').body;
assert.equal(new DataView(preview.buffer).getBigUint64(65),3n,'selected row revision replaced');
assert.equal(ids.commit.disabled,true,'stale selection enabled commit');
ids.browse.oninput();assert.equal(ids['next-page'].disabled,true);
console.log('collection page form: rows, original key selection, stale revision and query edits passed');
