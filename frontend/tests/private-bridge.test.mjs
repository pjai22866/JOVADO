import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import ts from 'typescript';
async function load(file,replacements){
 let source=await readFile(new URL(file,import.meta.url),'utf8');
 for(const [a,b] of replacements) source=source.replace(a,b);
 const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
 return import(`data:text/javascript;base64,${Buffer.from(js).toString('base64')}`);
}
test('research uses private server authentication and correct payload',async()=>{
 const prior=process.env.TRADON_API_BRIDGE_TOKEN;
 process.env.TRADON_API_BRIDGE_TOKEN='private-test';
 try{
 const m=await load('../src/lib/server-api.ts', [['import "server-only";',''],['import { apiFetch } from "./api";','const apiFetch=async(path,init)=>({path,init});']]);
 const r=await m.getServerSymbolResearchReport(' reliance ');
 assert.equal(r.init.headers['x-tradon-api-bridge'],'private-test');
 assert.deepEqual(JSON.parse(r.init.body),{symbol:'RELIANCE',include_charts:true,include_comparison:false});
 }finally{if(prior===undefined)delete process.env.TRADON_API_BRIDGE_TOKEN;else process.env.TRADON_API_BRIDGE_TOKEN=prior;}
});
test('scanner authenticates upstream without reflecting private headers',async()=>{
 const prior=process.env.TRADON_API_BRIDGE_TOKEN, original=globalThis.fetch;
 process.env.TRADON_API_BRIDGE_TOKEN='private-test';
 try{
 let forwarded;
 globalThis.fetch=async(url,init)=>{forwarded=init;return new Response('{"ok":true}',{headers:{'content-type':'application/json','x-tradon-api-bridge':'private-test'}});};
 const m=await load('../src/app/api/scan-workspace-proxy/[...path]/route.ts', [['import { NextRequest, NextResponse } from "next/server";','const NextResponse=Response;']]);
 const req=new Request('http://localhost:3010/api/scan-workspace-proxy/catalog',{headers:{host:'localhost:3010'}});req.nextUrl=new URL(req.url);
 const response=await m.GET(req,{params:Promise.resolve({path:['catalog']})});
 assert.equal(forwarded.headers['x-tradon-api-bridge'],'private-test');
 assert.equal(response.headers.has('x-tradon-api-bridge'),false);
 assert.deepEqual(await response.json(),{ok:true});
 }finally{globalThis.fetch=original;if(prior===undefined)delete process.env.TRADON_API_BRIDGE_TOKEN;else process.env.TRADON_API_BRIDGE_TOKEN=prior;}
});
