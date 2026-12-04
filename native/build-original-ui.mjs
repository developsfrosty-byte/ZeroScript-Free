import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createRequire} from 'node:module';
const native=path.dirname(fileURLToPath(import.meta.url));
const root=path.dirname(native);
const dependencies=process.env.ZS_NODE_MODULES||path.join(native,'frontend/node_modules');
const require=createRequire(path.join(dependencies,'../package.json'));
const esbuild=require('esbuild');
const output=path.join(native,'frontend/dist');
if(fs.existsSync(output)){
 const resolved=fs.realpathSync(output);
 if(resolved!==path.join(fs.realpathSync(native),'frontend','dist'))throw Error('Unexpected UI build output path');
 fs.rmSync(resolved,{recursive:true,force:true});
}
fs.mkdirSync(output,{recursive:true});
let html=fs.readFileSync(path.join(root,'app_ui/index.html'),'utf8');
html=html.replace('<script src="/app.js"></script>','<script src="/native-adapter.js"></script>\n  <script src="/app.js"></script>');
fs.writeFileSync(path.join(output,'index.html'),html);
for(const name of ['app.js','styles.css','THIRD-PARTY-LICENSES.txt','INTER-LICENSE.txt']){
 const source=path.join(root,'app_ui',name);if(fs.existsSync(source))fs.copyFileSync(source,path.join(output,name));
}
esbuild.buildSync({entryPoints:[path.join(native,'frontend/src/native-adapter.ts')],outfile:path.join(output,'native-adapter.js'),bundle:true,minify:true,format:'iife',target:'chrome110',nodePaths:[dependencies]});
console.log('Restored original app_ui HTML, CSS and React/Motion bundle unchanged; added native IPC adapter.');
