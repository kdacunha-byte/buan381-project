// Run the same numerical engine embedded in the page at its default settings.
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'..'),C=require('../src/engine.js');
const data=JSON.parse(fs.readFileSync(path.join(root,'data/cleaned/embedded.json')));
C.init(data);fs.mkdirSync(path.join(root,'verification'),{recursive:true});
const benches={},tunes={},partition=['task,row_id,partition,fold'];
for(const t of ['f1','cyber']){let p=C.partition(data[t].length,C.defaults);data[t].forEach((r,i)=>partition.push([t,r.row_id,p.fold[i]>=0?'training':'holdout',p.fold[i]].join(',')));}
fs.writeFileSync(path.join(root,'verification/partitions.csv'),partition.join('\n')+'\n');
for(const t of ['f1','cyber']){console.time(t+' benchmark');benches[t]=C.benchmark(data[t],t,C.defaults);console.timeEnd(t+' benchmark');console.log(t,benches[t].results.map(r=>({id:r.spec.id,cv:r.cv,holdout:r.test,iterations:r.model.iterations})));console.time(t+' tuning');tunes[t]=C.tune(data[t],t,benches[t]);console.timeEnd(t+' tuning');}
const report=C.report(data,benches,tunes);
fs.writeFileSync(path.join(root,'verification/page-values.csv'),'key,value\n'+Object.entries(report).map(([k,v])=>k+','+v).join('\n')+'\n');
fs.writeFileSync(path.join(root,'verification/default-results.json'),JSON.stringify({settings:C.defaults,benchmarks:benches,tunings:tunes},(k,v)=>['X','y','ids'].includes(k)?undefined:v));
console.log('Computed',Object.keys(report).length,'reference values.');
