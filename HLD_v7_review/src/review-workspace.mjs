import {execFile} from 'node:child_process';
import {access,mkdtemp,readFile,realpath,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {promisify} from 'node:util';
import {artifactTarget,checkArtifactPath,resolveArtifact} from './artifacts.mjs';
import {commandIdentity, digest} from './policy.mjs';
import {dependencyState} from './workspace.mjs';
import {verificationKey} from './verification-identity.mjs';

const ownFile=fileURLToPath(import.meta.url);
const readers=new Set(['cat','grep','head','ls','pwd','tail','wc']);
const quote=s=>"'"+s.replaceAll("'","'\\''")+"'";
const shellArgv=argv=>argv.map(quote).join(' ');
const bwrap='/usr/bin/bwrap';
const readOnlyMounts=['--die-with-parent','--unshare-all','--ro-bind','/','/','--dev','/dev','--proc','/proc','--'];
const exec=promisify(execFile);
let usableBwrap;
let usableLandlock;

function readerPath(exe) {
  return process.platform==='win32'?path.join(process.env.ProgramFiles??'C:/Program Files','Git','usr','bin',exe+'.exe'):'/usr/bin/'+exe;
}

async function reviewScratch(root,delivery=[]) {
  const protectedPaths=[root,...delivery.map(key=>resolveArtifact(root,key).path)];
  for(const candidate of new Set([tmpdir(),'/tmp','/var/tmp'])) {
    try {
      const base=await realpath(candidate);
      if(protectedPaths.some(p=>base===p || base.startsWith(p+path.sep)))continue;
      const dir=await mkdtemp(path.join(base,'hld-critic-'));
      return {dir,cleanup:()=>rm(dir,{recursive:true,force:true,maxRetries:2})};
    }catch{/* Keep checks read-only if no external temp location is available. */}
  }
  return {};
}

function literal(root,args) {
  let command=args.command;
  let cwd=path.resolve(root,args.workdir??'.');
  let parsed=commandIdentity(command);
  if(parsed[0]!=='literal') {
    const stages=command.split('&&');
    if(stages.length!==2)return null;
    const [kind,cd,parts]=commandIdentity(stages[0]);
    if(kind!=='literal'||cd!=='cd'||parts.length!==1||parts[0].startsWith('-'))return null;
    cwd=path.resolve(cwd,parts[0]);
    command=stages[1];
    parsed=commandIdentity(command);
  }
  return parsed[0]==='literal'?{cwd,exe:parsed[1],argv:parsed[2]}:null;
}

function temporaryEntry(root,cmd) {
  if(!cmd || !/^(?:python[\d.]*|node)$/.test(path.basename(cmd.exe)) || !cmd.argv[0] || cmd.argv[0].startsWith('-'))return null;
  const file=path.resolve(cmd.cwd,cmd.argv[0]);
  try {artifactTarget(root,file);return null;}catch{/* Only explicitly invoked top-level temporary scripts are eligible. */}
  const base=path.dirname(file);
  if(![tmpdir(),'/tmp','/var/tmp'].includes(base) || !/^[\w.-]+\.(?:py|[cm]?js)$/.test(path.basename(file)))return null;
  return {base,file};
}

function directCompilation(cmd) {
  return cmd?.exe==='coqc' && cmd.argv.length===1 && /^[\w][\w.-]*\.v$/.test(cmd.argv[0]);
}

// Historical proof needs a complete input boundary. An arbitrary script may
// consult external state; a pinned system cat of one ordinary file cannot.
export async function reviewedFile(root,args) {
  const cmd=literal(root,args);
  if(cmd?.exe!=='cat' || cmd.argv.length!==1 || cmd.argv[0].startsWith('-'))return null;
  try {
    const target=artifactTarget(root,path.resolve(cmd.cwd,cmd.argv[0]));
    const version=(await dependencyState(root,[target]))[target];
    return version?.startsWith('file:')?{target,version}:null;
  }catch{return null;}
}

export async function priorReadProofs(root,history,{deliveryIdentity,evidence,current,options}) {
  if(!deliveryIdentity)return [];
  const proofs=[];
  const seen=new Set(current.map(r=>r.evidence_id));
  for(const r of history.slice(-12).reverse()) {
    const proof=r.file_proof;
    if(!proof || proof.delivery!==deliveryIdentity || !r.check_available || !r.passed ||
       r.basis?.level!=='attributed_correctness_basis' || !evidence[r.evidence_id] || seen.has(r.evidence_id))continue;
    const file=await reviewedFile(root,r.command);
    if(file && file.target===proof.target && file.version===proof.version && r.checker_version &&
        r.checker_version===await checkerVersion(root,r.command,options)) {
      seen.add(r.evidence_id);
      proofs.push({...r,reused_current_receipt:true});
    }
  }
  return proofs;
}

// Stage an ordinary single-input compiler invocation inside the guarded native
// action. Dependencies retain their relative paths; no writes reach originals.
const compileInCopy=`import os, shutil, stat, sys
from pathlib import Path
src=Path(sys.argv[1]).resolve()
dst=Path(os.environ['TMPDIR']).resolve()/'build'
try:
    if src == dst or src in dst.parents: raise ValueError('scratch inside source')
    dst.mkdir()
    count=size=0
    def fail(err): raise err
    for parent, dirs, files in os.walk(src,onerror=fail):
        for name in dirs+files:
            p=Path(parent)/name
            s=p.lstat()
            count+=1
            if count>4096: raise ValueError('source tree entry limit')
            q=dst/p.relative_to(src)
            if stat.S_ISDIR(s.st_mode): q.mkdir()
            elif stat.S_ISREG(s.st_mode):
                size+=s.st_size
                if size>64*1024*1024: raise ValueError('source tree size limit')
                shutil.copyfile(p,q)
            else: raise ValueError('source tree has an unsupported file type')
    os.chdir(dst)
    os.execvp('coqc',['coqc',sys.argv[2]])
except (ValueError,OSError) as err:
    sys.exit('HLD build copy unavailable: '+str(err))`;

// Track the identity of the evaluator separately from the artifact it tests.
// A general package command may select arbitrary tests and has no inferred
// immutable checker identity. Never treat two unknown identities as equal.
export async function checkerVersion(root,args,{delivery=[]}={}) {
  const cmd=literal(root,args);
  if(!cmd)return null;
  const {cwd,exe,argv}=cmd;
  const temporary=temporaryEntry(root,cmd);
  const checkerRoot=temporary?.base??root;
  const key=verificationKey(args);
  if(readers.has(exe)) {
    const program=readerPath(exe);
    try{await access(program);return digest(['system-reader',program,key]);}catch{return null;}
  }
  const name=path.basename(exe);
  let files=[];
  if(/^(?:node|python[\d.]*|bash|sh)$/.test(name) && argv[0] && !argv[0].startsWith('-'))files=[argv[0]];
  else if(/^(?:pytest|py\.test)$/.test(name) || (/^python[\d.]*$/.test(name) && argv[0]==='-m' && argv[1]==='pytest')) {
    const operands=name.startsWith('python')?argv.slice(2):argv;
    if(operands.some(a=>a.startsWith('-')&&!['-q','-v','-vv','-x'].includes(a)))return null;
    files=operands.filter(a=>!a.startsWith('-')).map(a=>a.split('::')[0]);
    if(!files.length)return null;
  }else if(directCompilation(cmd))files=[argv[0]];
  else if(exe.startsWith('./'))files=[exe];
  else return null;
  try {
    const names=files.map(f=>artifactTarget(checkerRoot,path.resolve(cwd,f)));
    const artifacts=temporary?[]:delivery;
    const state={};
    const queue=names.filter(f=>!artifacts.includes(f));
    while(queue.length) {
      const file=queue.shift();
      if(Object.hasOwn(state,file)||artifacts.includes(file))continue;
      if(Object.keys(state).length>=128)return null;
      const value=(await dependencyState(checkerRoot,[file]))[file];
      if(value==='missing' && !names.includes(file)){state[file]=value;continue;}
      if(!/^(?:file:|dir:)[a-f0-9]{64}$/.test(value))return null;
      state[file]=value;
      if(!value.startsWith('file:')||!/[.](?:[cm]?js|py)$/.test(file))continue;
      const absolute=await checkArtifactPath(checkerRoot,file);
      const source=await readFile(absolute,'utf8');
      const include=ref=>queue.push(artifactTarget(checkerRoot,path.resolve(path.dirname(absolute),ref)));
      if(file.endsWith('.py')) {
        for(const match of source.matchAll(/^\s*(?:import|from)\s+([\w]+(?:\.[\w]+)*)/gm)) {
          const ref=match[1].replaceAll('.','/');
          include(ref+'.py');include(ref+'/__init__.py');
        }
      }else {
        for(const match of source.matchAll(/(?:\bfrom\s*|\bimport\s*(?:\(\s*)?|\brequire\(\s*)['"](\.\.?\/[^'"]+)['"]/g)) {
          const ref=match[1];
          if(path.extname(ref))include(ref);
          else for(const ext of ['.js','.json','/index.js','/package.json'])include(ref+ext);
        }
      }
    }
    return digest([key,checkerRoot,names,state]);
  }catch{return null;}
}

// The runner uses the same kernel/filesystem as DSH. Paths such as /app keep
// their meaning. DSH still dispatches and accounts the entire native command.
export async function prepareReviewCheck(root,args,options={}) {
  if(args.run_in_background||args.sandbox_permissions||args.justification)
    return {version:null,unavailable:'Review requires a foreground check without an escalation.'};
  const version=await checkerVersion(root,args,options);
  const wrap=(argv,mode,workdir=args.workdir)=>({mode,version,
    args:{...args,command:shellArgv(argv),...(workdir?{workdir}:{})}});
  const cmd=literal(root,args);
  const tmpScript=temporaryEntry(root,cmd);
  if(tmpScript && !version) {
    const key=artifactTarget(tmpScript.base,tmpScript.file);
    if((await dependencyState(tmpScript.base,[key]))[key]==='missing')
      return {version:null,missing_entry:true,unavailable:'Planned temporary checker does not exist. Use an existing check or an inline independent check with public inputs.'};
  }
  const build=directCompilation(cmd);
  const reader=cmd && readers.has(cmd.exe) && version
    ?[readerPath(cmd.exe).replaceAll('\\','/'),...cmd.argv]:null;
  const shell=process.platform==='win32'?path.join(process.env.ProgramFiles??'C:/Program Files','Git','bin','bash.exe').replaceAll('\\','/'):'/bin/bash';
  const command=build?shellArgv(['/usr/bin/python3','-I','-S','-c',compileInCopy,cmd.cwd,cmd.argv[0]]):reader?shellArgv(reader):args.command;
  const cwd=reader?cmd.cwd:args.workdir;
  const sh=[shell,'--noprofile','--norc','-c',command];
  if(!build && options.sandbox?.confine) {
    try {
      const result=await options.sandbox.confine(sh,{mode:'read-only',workspaceRoot:root,sessionId:options.sessionId},options.signal);
      if(result.enforcement==='full')return {...wrap(result.argv,'dsh-read-only',cwd),runner:result};
    }catch(error){if(options.signal?.aborted)throw error;}
  }
  if(process.platform==='linux') {
    usableBwrap??=exec(bwrap,[...readOnlyMounts,'/bin/true'],{timeout:3000}).then(()=>true,()=>false);
    const mounts=process.env.KZ_APPWORLD==='1'?readOnlyMounts.map(x=>x==='--unshare-all'?'--unshare-pid':x):readOnlyMounts;
    if(await usableBwrap) {
      const {dir,cleanup}=await reviewScratch(root,options.delivery);
      if(build&&!dir)return {version,unavailable:'Private compiler workspace unavailable.'};
      const scratch=dir?['--tmpfs',dir,'--setenv','TMPDIR',dir,'--setenv','TEMP',dir,'--setenv','TMP',dir]:[];
      return {...wrap([bwrap,...mounts.slice(0,-1),...scratch,'--',...sh],build?'bwrap-build-copy':'bwrap',cwd),cleanup};
    }
    usableLandlock??=exec(process.execPath,[ownFile,'--linux-review','/bin/true'],{timeout:3000}).then(()=>true,()=>false);
    if(await usableLandlock) {
      const {dir,cleanup}=await reviewScratch(root,options.delivery);
      if(build&&!dir)return {version,unavailable:'Private compiler workspace unavailable.'};
      return {...wrap([process.execPath,ownFile,'--linux-review',command,...(dir?[dir]:[])],build?'landlock-build-copy':'landlock',cwd),cleanup};
    }
  }
  // Portable fallback for ordinary trusted CLI checks. Limit the runtime
  // and its options; a shell string must never pass through this fallback.
  if(cmd?.exe==='node' && cmd.argv[0] && !cmd.argv[0].startsWith('-')) {
    const prepared=wrap([process.execPath.replaceAll('\\','/'),'--permission','--allow-fs-read=*','--',...cmd.argv],'node-read-only',cmd.cwd);
    prepared.args.command='NODE_OPTIONS= NODE_PATH= '+prepared.args.command;
    return prepared;
  }
  if(reader)return wrap(reader,'system-reader',cwd);
  return {version,unavailable:'No read-only execution backend for this check.'};
}

export function reviewGuardError(prepared,row) {
  const stderr=String(row?.stderr??'');
  if(!row?.exitCode)return null;
  const runner=prepared.runner?.runnerFailureRules?.some(rule=>
    (!rule.allowedExitCodes||rule.allowedExitCodes.includes(row.exitCode)) &&
    rule.fatalSignatures.some(s=>stderr.toLowerCase().includes(s.toLowerCase())));
  if(runner||/^(?:HLD read-only runner unavailable:|HLD build copy unavailable:|bwrap:)/m.test(stderr))
    return 'Read-only checker runtime unavailable.';
  if(/ERR_ACCESS_DENIED|Read-only file system|attempt to write a readonly database|Permission denied|Operation not permitted/i.test(stderr))
    return 'Checker encountered a filesystem permission boundary.';
  return null;
}

// Older container images may lack bubblewrap, or disallow its mount
// namespaces. Use the system Python and kernel enforcement. Landlock ABI 3
// covers open-for-write, truncate and directory changes. seccomp also blocks
// metadata mutation, which that Landlock ABI cannot restrict. No permissive
// retry occurs if a primitive is missing or the container rejects setup.
const linuxGuard=`import ctypes as C, errno, os, platform, sys
try:
    if platform.machine() not in ('x86_64', 'aarch64'):
        raise RuntimeError('unsupported kernel architecture')
    libc = C.CDLL(None, use_errno=True)
    def checked(ret):
        if ret < 0: raise OSError(C.get_errno(), 'kernel restriction failed')
        return ret
    abi = checked(libc.syscall(444, 0, 0, 1))
    if abi < 3: raise RuntimeError('Landlock ABI >= 3 required')
    rights = (1 << 1) | sum(1 << i for i in range(4, 15))
    rules = C.c_uint64(rights)
    fd = checked(libc.syscall(444, C.byref(rules), C.sizeof(rules), 0))
    class PathRule(C.Structure):
        _pack_ = 1
        _fields_ = [('allowed', C.c_uint64), ('parent_fd', C.c_int32)]
    def allow(target, mask):
        handle = os.open(target, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW)
        try: checked(libc.syscall(445, fd, 1, C.byref(PathRule(mask, handle)), 0))
        finally: os.close(handle)
    allow('/dev/null', 1 << 1)
    if len(sys.argv) == 3:
        scratch = sys.argv[2]
        allow(scratch, rights)
        for name in ('TMPDIR', 'TMP', 'TEMP'): os.environ[name] = scratch
    checked(libc.prctl(38, 1, 0, 0, 0))
    checked(libc.syscall(446, fd, 0))
    os.close(fd)
    sc = C.CDLL('libseccomp.so.2')
    sc.seccomp_init.argtypes = [C.c_uint32]
    sc.seccomp_init.restype = C.c_void_p
    sc.seccomp_rule_add.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint]
    sc.seccomp_load.argtypes = [C.c_void_p]
    ctx = sc.seccomp_init(0x7fff0000)
    if not ctx: raise RuntimeError('seccomp initialization failed')
    blocked = ('chmod fchmod fchmodat fchmodat2 chown fchown lchown fchownat utime utimes futimesat '
               'utimensat setxattr lsetxattr fsetxattr removexattr lremovexattr fremovexattr '
               'mount umount2 move_mount mount_setattr fsopen open_tree pivot_root ptrace '
               'process_vm_writev pidfd_getfd io_uring_setup fanotify_init bpf')
    for name in blocked.split():
        number = sc.seccomp_syscall_resolve_name(name.encode())
        if number >= 0 and sc.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, number, 0) != 0:
            raise RuntimeError('seccomp restriction failed')
    if sc.seccomp_load(ctx) != 0: raise RuntimeError('seccomp filter unavailable')
except Exception as exc:
    print('HLD read-only runner unavailable:', exc, file=sys.stderr)
    sys.exit(125)
os.environ.pop('BASH_ENV', None)
os.environ.pop('ENV', None)
os.execv('/bin/bash', ['bash', '--noprofile', '--norc', '-c', sys.argv[1]])
`;
if(process.argv[1] && path.resolve(process.argv[1])===ownFile && process.argv[2]==='--linux-review') {
  try {
    if(process.platform!=='linux'||![4,5].includes(process.argv.length))throw Error('invalid invocation');
    process.execve('/usr/bin/python3',['python3','-I','-S','-c',linuxGuard,...process.argv.slice(3)],process.env);
  }catch(error){
    console.error('HLD read-only runner unavailable:',error.message);
    process.exitCode=125;
  }
}
