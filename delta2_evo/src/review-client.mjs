import http from 'node:http';
try {
  const data=Buffer.from(process.argv[2],'base64url');
  const result=await new Promise((resolve,reject)=>{
    const req=http.request({socketPath:'/run/evo/review.sock',method:'POST',path:'/check',
      headers:{'Content-Length':data.length}},res=>{
        let raw='';
        res.setEncoding('utf8');
        res.on('data',chunk=>{raw+=chunk;});
        res.on('error',reject);
        res.on('end',()=>resolve(raw));
      });
    req.on('error',reject);
    req.setTimeout(135000,()=>req.destroy(new Error('timeout')));
    req.end(data);
  });
  const {code,out,err}=JSON.parse(result);
  if(!Number.isInteger(code)||code<0||code>255)throw Error('invalid exit code');
  process.stdout.write(out);
  process.stderr.write(err);
  process.exitCode=code;
} catch {
  console.error('HLD read-only runner unavailable: isolated execution failed');
  process.exitCode=125;
}
