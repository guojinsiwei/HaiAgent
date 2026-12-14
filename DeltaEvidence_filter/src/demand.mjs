// A deliberately narrow behavioral proxy: case-sensitive reuse of a concrete
// artifact or value in the immediately following historical native tool input.
// No policy, host, score, or retrospective grader signal enters this module.
const generic = new Set([
  'BENCHMARK_INSTRUCTION.md', 'instruction.md', 'README.md', 'AGENTS.md',
  'test_outputs.py', 'run-tests.sh', 'run_tests.sh', 'pytest.ini',
  'setup.py', 'pyproject.toml', 'requirements.txt', 'package.json',
  'package-lock.json', 'CMakeLists.txt', 'a.out', 'main.py', 'main.c',
  'main.cpp', 'main.rs', 'output.txt', 'input.txt', 'solution.py',
  '__name__', '__main__', '__file__', '__init__', '__init__.py', '__pycache__',
  'return_code', 'exit_code', 'exitCode', 'file_path', 'call_id', 'callId',
  'tool_call', 'tool_result', 'evidence_ids', 'raw_ref', 'rawRef',
  'public_check_passed', 'public_check_failed', 'semanticRoute',
  'stdout_bytes', 'stderr_bytes', 'stdout_tail', 'stderr_tail', 'next_offset',
  'total_chars', 'wall_time', 'apply_patch', 'end_patch', 'write_stdin',
  'exec_command', 'tool_calls', 'input_tokens', 'output_tokens', 'trace_id',
  'os.path', 'os.getcwd', 'sys.argv', 'sys.stdout', 'sys.stderr',
  'json.load', 'json.loads', 'json.dump', 'json.dumps', 'subprocess.run',
  'read_text', 'write_text', 'read_bytes', 'write_bytes',
]);
const genericPath = /^(?:\/(?:app|work|workspace|tmp|root|home|data|src|tests|solution|usr|etc|var|dev|bin)|~|\.{1,2})$/;
const systemPath = /^(?:\/dev\/(?:null|stdin|stdout|stderr|zero)|\/(?:usr\/)?(?:s?bin)\/[\w.+-]+|\/proc\/(?:self|[0-9]+)(?:\/.*)?)$/;
const protocolWord = /^(?:kz_|hld_|recuris_|semantic_route_|kz\.|recuris\.|HLD_ROUTE_|[ER]\d+$)/;
const fileName = /^[\w.-]+\.(?:c|cc|cpp|cxx|h|hpp|py|pyi|js|jsx|ts|tsx|mjs|cjs|rs|go|java|class|sh|bash|sql|ya?ml|toml|ini|xml|jsonl?|csv|tsv|md|txt|tex|html?|css|log|dat|bin|o|a|so|png|jpe?g|ppm|wav|mp[34]|npy|npz|pt|pth|pkl|pdb|parquet|safetensors|gz|zip|tar|lock|diff|patch|out)$/i;
const qualifiedSymbol = /^[A-Za-z_$][\w$]*(?:(?:\.|::)[A-Za-z_$][\w$]*)+$/;
const snakeOrCamel = /^(?:[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+|[a-z][a-z0-9]*(?:[A-Z][a-zA-Z0-9]*)+|[A-Z][a-z0-9]+(?:[A-Z][a-zA-Z0-9]*)+)$/;
const fraction = /^-?(?:0|[1-9]\d{0,8})\.\d{3,12}$/;
const toolOption = /^--?[A-Za-z]/;
const tokenPattern = /(?:[A-Za-z0-9_.$~\\/-]+(?:::[A-Za-z0-9_.$~\\/-]+)*)/g;

/** Extract the same exact-match vocabulary from raw receipts, calls and shown text. */
export function anchors(text) {
  const result = new Set();
  if (!text) return result;
  if (typeof text !== 'string') throw new TypeError('expected textual native tool data');
  for (const match of text.matchAll(tokenPattern)) {
    const word = match[0].replace(/[.,]+$/, '').replace(/\/+$/, '');
    if (word.length < 4 || word.length > 160 || generic.has(word) || toolOption.test(word) ||
        protocolWord.test(word) || genericPath.test(word) || systemPath.test(word)) continue;
    if (word.includes('/') || word.includes('\\')) {
      const leaf = word.split(/[\\/]/).at(-1);
      // Generic script and protocol filenames stay generic with an absolute prefix.
      if (!/[A-Za-z]/.test(leaf) || generic.has(leaf) || protocolWord.test(leaf) ||
          word.startsWith('//') || !/^[~.\w/\\-]+$/.test(word)) continue;
      result.add(word);
    } else if (fileName.test(word) || qualifiedSymbol.test(word) || snakeOrCamel.test(word) ||
               (fraction.test(word) && /[1-9]/.test(word.split('.')[1]))) {
      result.add(word);
    }
  }
  return result;
}

/**
 * Call once per run. Each step is one completed native-tool batch. inputText
 * combines its actual arguments and nextText the next native batch's arguments.
 * Past appearances suppress attribution, as do ambiguous sources within a batch.
 * includeSeen is a sensitivity check for repeated observations: an
 * anchor may have been available earlier, but the next call mentions it again.
 */
export function labeledSteps(steps, {includeSeen = false} = {}) {
  const known = new Set();
  return steps.map(({receipts, inputText, nextText}) => {
    const input = anchors(inputText);
    for (const word of input) known.add(word);
    const owner = new Map();
    const demand = new Map();
    for (const {id, stdout, stderr} of receipts) {
      if (demand.has(id)) throw new Error('duplicate receipt ID within a batch');
      demand.set(id, new Set());
      for (const word of anchors([stdout, stderr].filter(Boolean).join('\n'))) {
        if (input.has(word) || (!includeSeen && known.has(word))) continue;
        if (!owner.has(word)) owner.set(word, id);
        else if (owner.get(word) !== id) owner.set(word, null);
      }
    }
    for (const word of anchors(nextText)) {
      const id = owner.get(word);
      if (id != null) demand.get(id).add(word);
    }
    for (const word of owner.keys()) known.add(word);
    return demand;
  });
}
