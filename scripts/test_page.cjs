/* Browser acceptance tests. Run after building index.html. */
const fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url');
const pw=require('playwright'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'..'),out=path.join(root,'verification');
(async()=>{
 const browser=await pw.chromium.launch({headless:true,channel:'chrome'});
 const context=await browser.newContext({viewport:{width:1440,height:1000},offline:true});
 const page=await context.newPage(),errors=[],network=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});page.on('request',r=>{if(/^https?:/.test(r.url()))network.push(r.url());});
 await page.goto(pathToFileURL(path.join(root,'index.html')).href);
 await page.waitForFunction(()=>window.ProjectLab&&['f1','cyber'].every(t=>ProjectLab.state.bench[t]&&!ProjectLab.state.busy[t]),{},{timeout:60000});
 const result=await page.evaluate(()=>({checks:ProjectLab.browserAudit(),values:ProjectLab.Core.report(ProjectLab.DATA,ProjectLab.state.bench,ProjectLab.state.tuning),partitions:ProjectLab.partitionCSV(['f1','cyber']),counts:Object.fromEntries(Object.entries(ProjectLab.DATA).map(([t,r])=>[t,{rows:r.length,columns:Object.keys(r[0]).length}]))}));
 fs.writeFileSync(path.join(out,'browser-values.csv'),'key,value\n'+Object.entries(result.values).map(([k,v])=>k+','+v).join('\n')+'\n');
 fs.writeFileSync(path.join(out,'browser-partitions.csv'),result.partitions);
 let reference=Object.fromEntries(fs.readFileSync(path.join(out,'page-values.csv'),'utf8').trim().split('\n').slice(1).map(l=>{let [k,v]=l.split(',');return[k,Number(v)];}));
 const comparisons=Object.entries(reference).map(([k,v])=>({key:k,equal:Number(result.values[k]).toPrecision(3)===Number(v).toPrecision(3),absDifference:Math.abs(result.values[k]-v)}));
 let checks=[...result.checks,['No browser errors',errors.length===0],['No external requests while offline',network.length===0],['All '+comparisons.length+' browser values match reference to 3 significant digits',comparisons.every(c=>c.equal)&&Object.keys(result.values).length===comparisons.length],['Exported browser partitions exactly match replication input',result.partitions===fs.readFileSync(path.join(out,'partitions.csv'),'utf8')],['Seed locks initially unchecked',!(await page.locator('#f1-lock').isChecked())&&!(await page.locator('#cyber-lock').isChecked())]];
 const prose=JSON.parse(fs.readFileSync(path.join(root,'content/student-prose.json'),'utf8'));
 checks.push(['Ten numbered parts with all student explanations and the complete closing comparison',await page.evaluate(p=>
   document.querySelectorAll('main section').length===10&&Object.entries(p.parts).every(([n,body])=>document.querySelector('#part'+n+' .intro').textContent.includes(body))&&Object.values(p.closing).every(s=>s&&document.querySelector('#part9').textContent.includes(s))&&!/working explanation|student response pending|working activity/i.test(document.body.innerText),prose)]);
 for(const lang of ['R','py']){
   const el=page.locator('[id="source-replication.'+lang+'"]');
   checks.push(['Full collapsed replication.'+lang+' matches the separate script',await el.textContent()===fs.readFileSync(path.join(root,'scripts/replication.'+lang),'utf8')&&!(await el.isVisible())]);
 }
 for(const t of ['f1','cyber']){
   const check=await page.evaluate(t=>{
     const cols=Object.keys(ProjectLab.DATA[t][0]);
     const table=document.getElementById(t+'-data-card').innerText;
     return cols.every(name=>table.includes(name))&&document.querySelectorAll('#'+t+'-data-card tbody tr').length===7;
   },t);
   checks.push([t+' data card defines all seven columns',check]);
   const dropdown=page.locator('#'+t+'-distribution'),start=await dropdown.inputValue();
   let ok=true;
   for(const option of await dropdown.locator('option').evaluateAll(els=>els.map(e=>e.value))){
     await dropdown.selectOption(option);
     ok=ok&&await page.locator('#'+t+'-distribution-chart svg').count()===1&&await page.locator('#'+t+'-stats table').count()>0;
   }
   await dropdown.selectOption(start);
   checks.push([t+' distributions and summaries for all model variables',ok]);
   checks.push([t+' benchmark and tuning summaries include all models and improvement verdicts',await page.evaluate(t=>{
     const count=id=>document.querySelectorAll('#'+t+id+' tbody tr').length;
     return count('-benchmark-table')===(t==='f1'?7:4)&&count('-tune-summary')===(t==='f1'?7:4)&&document.getElementById(t+'-tune-summary').innerText.includes('Improved')&&document.getElementById(t+'-tune-verdict').innerText.includes('ranking');
   },t)]);
 }
 await page.screenshot({path:path.join(out,'desktop-introduction.png')});
 // Independently read every frequency row, histogram bar and class split from the display.
 const distributionCheck=await page.evaluate(report=>{
   const select=(id,name)=>{const e=document.getElementById(id);e.value=name;e.dispatchEvent(new Event('change'));};
   let fields=0,categories=0,bars=0,categoryOK=true,histogramOK=true;
   for(const t of ['f1','cyber']){
     const drop=t+'-distribution', initial=document.getElementById(drop).value;
     for(const item of [...document.getElementById(drop).options]){
       const k=item.value;select(drop,k);
       if(['team_name','compound','phishing'].includes(k)){
         const rows=document.querySelector('#'+t+'-stats table').querySelectorAll('tbody tr');
         for(const row of rows){
           const [label,count,share]=Array.from(row.cells,c=>c.textContent);
           const level=k==='phishing'?label.includes('(1)')?'1':'0':label.replaceAll(' ','_');
           const prefix=t+'.frequency.'+k+'.'+level;
           categoryOK=categoryOK&&+count===report[prefix+'.count']&&share===(100*report[prefix+'.share']).toFixed(2)+'%';
           categories++;
         }
         continue;
       }
       const checkBars=(id,groups)=>{
         const rects=document.querySelectorAll('#'+id+' rect[data-bin]');
         const n=Object.keys(report).filter(key=>key.startsWith(t+'.histogram.'+k+'.')&&key.endsWith('.count')).length;
         histogramOK=histogramOK&&rects.length===n*groups;
         for(const rect of rects){
           const {bin,group,count}=rect.dataset;
           const key=t+'.histogram.'+k+'.'+bin+'.'+group;
           histogramOK=histogramOK&&+count===report[key]&&(+rect.getAttribute('height')>0)===(+count>0);
           bars++;
         }
       };
       checkBars(t+'-distribution-chart',1);fields++;
       if(t==='cyber'){select('cyber-by-class',k);checkBars('cyber-class-distribution',2);}
     }
     select(drop,initial);
   }
   select('cyber-by-class','host_length');
   return {categoryOK,histogramOK,fields,categories,bars};
 },result.values);
 checks.push(['Displayed frequencies and shares match all 14 exported category levels',distributionCheck.categoryOK&&distributionCheck.categories===14]);
 checks.push(['All 85 pooled bars and 86 class-specific bars match the numeric report',distributionCheck.histogramOK&&distributionCheck.bars===171&&distributionCheck.fields===7]);
 if(!distributionCheck.histogramOK||!distributionCheck.categoryOK)console.error(distributionCheck);
 await page.selectOption('#f1-distribution','team_name');
 checks.push(['All ten team labels are separated vertically',await page.locator('.team-bars g').evaluateAll(groups=>{
   const boxes=groups.map(g=>g.querySelector('text').getBoundingClientRect());
   return boxes.length===10&&boxes.every((box,i)=>i===0||box.top>=boxes[i-1].bottom);
 })]);
 await page.locator('#f1-distribution-chart').screenshot({path:path.join(out,'team-frequency.png')});
 await page.selectOption('#f1-distribution','lap_number');
 // Each model appears exactly once. Both tuned penalties stay visible in that row.
 const checkTuning=async t=>page.evaluate(t=>{
   const b=ProjectLab.state.bench[t],tuning=ProjectLab.state.tuning[t];
   const rows=[...document.querySelectorAll('#'+t+'-tune-summary tbody tr')];
   if(rows.length!==b.results.length)return false;
   const score=(text,m)=>t==='f1'?Math.abs(+text-m.rmse)<=.00000051:text===(100*m.accuracy).toFixed(2)+'% / '+m.auc.toFixed(4);
   const imp=(a,z,lower=false)=>Math.abs(a-z)<=1e-10?'Same':((lower?z<a:z>a)?'Yes':'No');
   return b.results.every((base,i)=>{
     const id=base.spec.id,row=rows[i],c=row.cells,cols=j=>[...c[j].querySelectorAll('.tune-line')].map(e=>e.textContent);
     const methods=['knn','spline'].includes(id)?['complexity']:['ridge','lasso'];
     if(row.dataset.model!==id||c.length!==7||!score(c[2].textContent,base.cv)||!score(c[4].textContent,base.test))return false;
     if(![1,3,5,6].every(k=>cols(k).length===methods.length))return false;
     return methods.every((name,j)=>{
       const best=tuning[id][name].best,setting=cols(1)[j],old=base.test,now=best.test;
       const verdict=t==='f1'?imp(old.rmse,now.rmse,true):imp(old.accuracy,now.accuracy)+' / '+imp(old.auc,now.auc);
       return (name==='complexity'||setting.toLowerCase().startsWith(name))&&setting.endsWith('= '+best.value)
        &&score(cols(3)[j],best.cv)&&score(cols(5)[j],now)&&cols(6)[j]===verdict;
     });
   });
 },t);
 for(const t of ['f1','cyber']){
   checks.push([t+' grouped settings, CV and holdout metrics and verdicts match every tuned fit',await checkTuning(t)]);
   await page.locator('#'+t+'-tune-summary').screenshot({path:path.join(out,'summary-'+t+'.png')});
 }
 const partitionCount=()=>page.evaluate(()=>[...document.querySelectorAll('#cyber-partition svg g[clip-path] > *')].reduce((a,item)=>{const key=item.tagName==='circle'?'training':item.getAttribute('fill')==='none'?'boundaries':'holdout';a[key]++;return a;},{training:0,holdout:0,boundaries:0}));
 const shown=await partitionCount();
 for(const m of ['logit','knn'])await page.locator('#boundary-'+m).uncheck();
 const hidden=await partitionCount();
 for(const m of ['lpm','logit','probit','knn'])await page.locator('#boundary-'+m).check();
 const all=await partitionCount();
 checks.push(['Partition shows 1400 blue dots and 600 red triangles. Model boundaries can be overlaid or hidden',shown.training===1400&&shown.holdout===600&&shown.boundaries>0&&hidden.boundaries===0&&all.boundaries>shown.boundaries&&await page.locator('#boundaries svg').count()===4]);
 await page.locator('#boundary-y').selectOption('host_hyphen_count');
 checks.push(['Changing the boundary axes redraws the partition',await page.locator('#cyber-partition').innerText().then(t=>t.toLowerCase().includes('hyphen'))]);
 await page.locator('#boundary-y').selectOption('host_digit_count');
 for(const m of ['lpm','probit'])await page.locator('#boundary-'+m).uncheck();
 for(const m of ['lpm','logit','probit','knn']){
   await page.locator('#diagnostic-model').selectOption(m);
   const matrix=await page.locator('#confusion table strong').allTextContents();
   checks.push([m+' confusion matrix covers the 600 holdout rows',matrix.length===4&&matrix.reduce((s,v)=>s+Number(v),0)===600]);
 }
 const rocMarkers=()=>page.locator('#roc svg circle').evaluateAll(els=>els.map(el=>el.getAttribute('cy')));
 const original=await rocMarkers();
 await page.locator('#threshold').fill('0.4');
 await page.locator('#threshold').dispatchEvent('input');
 const updated=await rocMarkers();
 checks.push(['All four ROC points move. KNN at 40% has TN 266, FP 92, FN 75, TP 167',original.length===4&&updated.every((v,i)=>v!==original[i])&&(await page.locator('#confusion table strong').allTextContents()).join(',')==='266,92,75,167']);
 await page.locator('#threshold').fill('0.5');await page.locator('#threshold').dispatchEvent('input');
 checks.push(['KNN at 50% has TN 336, FP 22, FN 109, TP 133',(await page.locator('#confusion table strong').allTextContents()).join(',')==='336,22,109,133']);
 for(const [id,name]of[['f1-benchmark-table','desktop-regression.png'],['confusion','desktop-classification.png'],['f1-tune-errors','desktop-tuning.png'],['map-linear','desktop-parameter-search.png']]){await page.locator('#'+id).scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,name)});}
 await page.locator('#poly-map-x').selectOption('3');await page.locator('#poly-map-y').selectOption('4');checks.push(['Polynomial coefficient coordinates can be selected',await page.locator('#map-poly').innerText().then(s=>s.includes('β3')&&s.includes('β4'))]);
 const downloadEvent=page.waitForEvent('download');await page.locator('#export-all-partitions').click();const downloaded=await downloadEvent;checks.push(['Partition download contains actual browser assignments',fs.readFileSync(await downloaded.path(),'utf8')===result.partitions]);
 await page.locator('#threshold').fill('0.3');await page.locator('#threshold').dispatchEvent('input');let after=await page.locator('#confusion').innerText();await page.locator('#threshold').fill('0.5');await page.locator('#threshold').dispatchEvent('input');checks.push(['Threshold updates confusion matrix',after!==await page.locator('#confusion').innerText()]);
 await page.locator('#f1-lock').check();await page.locator('[data-run="f1"]').click();await page.waitForFunction(()=>!ProjectLab.state.busy.f1);checks.push(['Locked seed reproduces benchmark',await page.evaluate(old=>JSON.stringify(ProjectLab.Core.report(ProjectLab.DATA,ProjectLab.state.bench,ProjectLab.state.tuning))===JSON.stringify(old),result.values)]);
 await page.locator('#f1-lock').uncheck();await page.locator('[data-run="f1"]').click();await page.waitForFunction(()=>!ProjectLab.state.busy.f1,{},{timeout:60000});checks.push(['Unlocked repartition changes visible seed and rows',await page.evaluate(old=>ProjectLab.state.settings.f1.seed!==10&&ProjectLab.partitionCSV(['f1','cyber'])!==old,result.partitions)]);
 await page.locator('#part3 [data-reset="f1"]').first().click();await page.waitForFunction(()=>!ProjectLab.state.busy.f1);checks.push(['Restore defaults reproduces original results',await page.evaluate(old=>JSON.stringify(ProjectLab.Core.report(ProjectLab.DATA,ProjectLab.state.bench,ProjectLab.state.tuning))===JSON.stringify(old),result.values)]);
 for(const t of ['f1','cyber']){const ids=await page.locator('#'+t+'-tune-model option').evaluateAll(els=>els.map(e=>e.value));for(const id of ids){await page.locator('#'+t+'-tune-model').selectOption(id);let max=await page.locator('#'+t+'-tune-index').getAttribute('max');await page.locator('#'+t+'-tune-index').fill(max);await page.locator('#'+t+'-tune-index').dispatchEvent('input');if(!['spline','knn'].includes(id))await page.locator('#'+t+'-penalty').selectOption('lasso');}}
 await page.locator('#f1-knots').selectOption('1');await page.waitForFunction(()=>!ProjectLab.state.busy.f1,{},{timeout:60000});checks.push(['Changing knots refits spline with correct parameter count',await page.evaluate(()=>ProjectLab.state.bench.f1.results.find(r=>r.spec.id==='spline').model.beta.length===3)]);
 await page.locator('#cyber-folds').selectOption('10');await page.waitForFunction(()=>!ProjectLab.state.busy.cyber,{},{timeout:60000});checks.push(['Ten-fold classification fitting converges',await page.evaluate(()=>ProjectLab.state.bench.cyber.part.k===10&&ProjectLab.state.bench.cyber.results.every(r=>r.model.converged))]);
 checks.push(['Tuning summaries recalculate after knot and fold changes',await checkTuning('f1')&&await checkTuning('cyber')]);
 const stress=await page.evaluate(()=>ProjectLab.stressSeeds());checks.push(['Seeds 10, 42 and 381 complete both benchmarks',stress.length===6&&stress.every(r=>r[2]!=='Fit error')]);fs.writeFileSync(path.join(out,'seed-stress.json'),JSON.stringify(stress,null,2)+'\n');
 await page.reload();await page.waitForFunction(()=>window.ProjectLab&&['f1','cyber'].every(t=>ProjectLab.state.bench[t]&&!ProjectLab.state.busy[t]),{},{timeout:60000});checks.push(['Reload reproduces full numeric report',await page.evaluate(old=>JSON.stringify(ProjectLab.Core.report(ProjectLab.DATA,ProjectLab.state.bench,ProjectLab.state.tuning))===JSON.stringify(old),result.values)]);
 checks.push(['Reload reproduces the rows and folds for both datasets',await page.evaluate(old=>ProjectLab.partitionCSV(['f1','cyber'])===old,result.partitions)]);
 await page.setViewportSize({width:390,height:844});await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.join(out,'mobile-introduction.png')});checks.push(['No page-level horizontal overflow at 390px',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)]);await page.locator('#confusion').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'mobile-classification.png')});checks.push(['All controls remain error-free',errors.length===0]);
 checks.push(['Both grouped comparison tables fit on a 390px screen',await page.evaluate(()=>[...document.querySelectorAll('.tuning-summary')].every(table=>table.scrollWidth<=table.parentElement.clientWidth+1))]);
 await page.locator('#cyber-tune-summary').screenshot({path:path.join(out,'summary-mobile.png'),style:'nav {visibility:hidden !important}'});
 let preview=null;if(process.argv.includes('--preview')){const request=await pw.request.newContext();const response=await request.get('http://127.0.0.1:3810/');preview={url:response.url(),status:response.status()};checks.push(['Local preview returns HTTP 200',response.status()===200]);await request.dispose();}
 const report={activitySha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(root,'index.html'))).digest('hex'),generatedAt:new Date().toISOString(),browser:'Google Chrome (Playwright)',offline:true,preview,counts:result.counts,checks:checks.map(([name,pass])=>({name,pass})),browserErrors:errors,networkRequests:network,numericComparisons:comparisons.length,maximumAbsoluteDifference:Math.max(...comparisons.map(c=>c.absDifference))};
 fs.writeFileSync(path.join(out,'browser-checks.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));await browser.close();if(checks.some(c=>!c[1]))process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1);});
