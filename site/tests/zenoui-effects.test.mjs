import assert from 'node:assert/strict';
import {test} from 'node:test';
import {describe} from '../public/zenoui/app-contract.js';
import {initial,step,view} from '../public/zenoui/app-state.js';
import {presentationView} from '../public/zenoui/ui-view.js';
const raw={fields:[
 {path:'pre.100.110',source:'state',index:0,type_name:'Count',domain:{kind:'int',min:'0',max:'3'},options:[],initial:'0'},
 {path:'command.101',source:'command',index:1,type_name:'Action',domain:{kind:'sum',type_id:101,variants:[120]},options:[{value:'120'}],initial:'120'}],reasons:[],enablement:{table:[false,false,false,true]},domain:'4',channels:[{id:'600',fields:['1001']}]};
const meta={format:'zenoui/metadata/1',title:'Refund',action:'command.101',fields:{'pre.100.110':{label:'Paid',unit:'cents'},'command.101':{label:'Action',unit:'unitless'}},variants:{'120':'Approve'},commands:{'120':{label:'Approve',consequential:true}},reasons:{},deliveryLabels:{'600':{label:'Payment',payload:{'1001':{label:'Amount',unit:'cents'}}}}};
const app=describe(raw,meta);
const delivery={ordinal:'0',channel:'600',destination:'payments-desk',idempotency:'7',payload:[{field:'1001',value:'2'}]};
function review(){
 let s=initial(app,'ab'.repeat(32)); const refreshed=step(s,{type:'Refresh'});s=refreshed.state;
 const binding=refreshed.intents[0].binding;
 const reply={input:binding.input,class:'Accept',reason:null,post:['2'],checked:'1',total:'1',outbox:[delivery]};
 s=step(s,{type:'Preview',binding,reply}).state;s=step(s,{type:'Review',command:'120'}).state;
 return {s,binding,reply};
}
test('confirmation_names_actual_order_destination_payload_units_and_key',()=>{
 const {s}=review();const rendered=presentationView(app,view(s));
 const text=JSON.stringify(rendered);
 for(const word of ['Payment','payments-desk','Amount 2 cents','key 7','Send 0'])assert.ok(text.includes(word),`confirmation hid ${word}`);
});
test('changed_preview_invalidates_consent_and_dispatch',()=>{
 for(const change of [d=>({...d,destination:'attacker'}),d=>({...d,ordinal:'1'}),d=>({...d,idempotency:'8'}),d=>({...d,payload:[{field:'1001',value:'3'}]})]){
  let {s,binding,reply}=review();s=step(s,{type:'Confirm'}).state;
  assert.equal(step(s,{type:'Dispatch',command:'120'}).intents.length,1);
  s=step(s,{type:'Preview',binding,reply:{...reply,outbox:[change(delivery)]}}).state;
  assert.equal(view(s).confirmation,null,'changed delivery retained confirmation');
  assert.equal(step(s,{type:'Dispatch',command:'120'}).intents.length,0,'changed delivery reused consent');
 }
});
test('an_effect_requires_confirmation_even_without_authored_consequence',()=>{
 const changed=structuredClone(meta);changed.commands['120'].consequential=false;
 const a=describe(raw,changed);let s=initial(a,'ab'.repeat(32));let r=step(s,{type:'Refresh'});s=r.state;
 s=step(s,{type:'Preview',binding:r.intents[0].binding,reply:{input:r.intents[0].binding.input,class:'Accept',reason:null,post:['2'],checked:'1',total:'1',outbox:[delivery]}}).state;
 assert.equal(step(s,{type:'Dispatch',command:'120'}).intents.length,0);
});

test('fresh_server_delivery_change_never_reaches_command',async()=>{
 const {DurableTransport}=await import('../public/zenoui/durable.js');
 const {s,binding,reply}=review();const calls=[],values=new Map();
 const storage={getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)};
 const session={contract:binding.contract,principal:binding.principal};
 const transport=new DurableTransport({description:app},'ab'.repeat(32),session,{storage,random:b=>b.fill(1),fetcher:async path=>{
   calls.push(path);return {ok:true,json:async()=>({reply:{...reply,outbox:[{...delivery,destination:'changed-desk'}]},command:'00'})};
 }});
 const message=new Promise(resolve=>transport.onmessage=({data})=>resolve(data));
 transport.postMessage({kind:'dispatch',binding,preview:reply});
 assert.equal((await message).kind,'error');
 assert.deepEqual(calls,['/preview'],'changed server delivery was dispatched');
 assert.equal(values.size,0,'changed delivery was saved as consented');
});
