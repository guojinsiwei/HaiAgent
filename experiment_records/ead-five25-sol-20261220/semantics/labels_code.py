ROUTES = {
    1: {
        'a': '测试体新增的 xfail 可能被旧求值结果漏掉，可在调用结束后按需重算',
        'b': '检查动态标记能否通过节点或夹具注册，供后续遍历读取',
        'c': '对照其他 pytest 版本或历史记录寻找已有的动态 xfail 处理办法',
    },
    6: {
        'a': '重塑后只恢复窗口同名坐标会漏掉辅助坐标，可按原坐标名集合恢复',
        'b': '查找其他 xarray 版本可供对照的坐标处理实现',
        'c': '排查 rolling 测试提前退出是否由运行环境或线程资源限制引起',
    },
    11: {
        'a': '递归发现文件时可能漏掉对父目录的过滤，需核对模块展开时的忽略规则',
        'b': '路径正则的转义和规范化可能让忽略表达式失去匹配能力',
    },
}

LABELS = {
    '01X': (
        'B0 B0 O0 O0 Pa Pa B0 Pa Pa Ra Da Pa '
        'Pb Pb Pa Pa Ra Ra Pa Ra Ra Ra Ra Ra'
    ),
    '01Y': (
        'O0 Pa Pa Pa Pa Da O0 Pa Pa Da F0 Pb '
        'Pc Rc Pc Pc Pc Pa Pc Pc I0 Pa F0 Pc '
        'Pa Pc Pc Pb Ia Da Va Ia Ia Va Va Ia'
    ),
    '06X': (
        'O0 Pa Pa Pa Pa Pa Pb Pa F0 Da Da Ia '
        'Da Va Ia Va I0 I0 B0 I0 I0 Va Ra Dc '
        'Pc Pc Dc Dc Pc Dc Pc Dc Dc Dc Va'
    ),
    '06Y': 'B0 Pa B0 B0 O0 Pa Pa Pa Da Pa Pa Da Da Ra Ra Ra Ia',
    '11Y': 'O0 Pa Pa Pa Pa Da Pb Pa Pa F0 Da Pa Da Pb Ia Pb Ia Db Db Pa Pb',
}

NOTES = {
    '01X': {
        5: '报告分支根据 xfailed 设置 wasxfail 和 XPASS，定位到标记求值结果的使用处。',
        6: 'evaluate_xfail_marks 遍历 item.iter_markers，回执中间省略，尚看不出刷新时点。',
        9: '已有测试检查静态标记、strict 与报告属性。',
        10: '与第 6 步所读主体重叠，未见新的刷新证据。',
        11: '函数内 add_marker 后 assert 0 仍为 1 failed，复现动态标记没有生效。',
        12: '扩大测试搜索见到非 Python Item 等用例，未验证测试体内添加标记的处理时点。',
        13: '找到节点的 add_marker、iter_markers 和 get_closest_marker 定义位置。',
        14: '查到夹具调用 self.node.add_marker，并找到测试中的节点注册样例。',
        15: '汇集 xfail 用例位置，显示 setup 异常与自定义 Item 场景。',
        16: '静态 @pytest.mark.xfail 样例直接断言 evaluate_xfail_marks 的返回值。',
        19: '展开测试清单，新增的是相邻 skip 和 teardown 用例位置。',
        20: '此前已查过同一批 xfail 和 add_marker 用例，此后反复查看已有源码和测试片段。',
    },
    '01Y': {
        3: '求值函数从节点遍历 xfail 标记，识别有条件和无条件标记。',
        4: '查到 xfailed_key 的两处求值写入，以及调用和生成报告时的读取位置。',
        6: '全库查该键只命中 skipping.py，排除了其他模块按同一键另行刷新的解释。',
        8: '已有用例断言 xfailed 数量，还覆盖 raises 匹配与不匹配的情况。',
        10: '函数内动态标记后断言触发 AssertionError，原例报告 1 failed。',
        11: '下载 pytest 6.1.0 时域名解析失败，未获得对照实现。',
        12: '找到夹具设置期间 request.applymarker 的已有测试，区别于测试体内添加。',
        13: '搜索本地源码仅返回工作树中的 skipping.py。',
        14: '仍是先前已见的 base 提交，展示的文件清单没有额外版本实现。',
        15: '本地发行包及缓存查询无匹配结果。',
        16: '历史变更记录含条件表达式求值和命令式 xfail，未见本例修复。',
        17: '未列出不可达提交，只有 Git 对象统计。',
        18: 'runner 按阶段选择 hook，并定位到生成报告及检查 wasxfail 的位置。',
        20: '版本标题搜索仅见 6.0.0rc1，未找到目标后续版本。',
        21: '读取发布说明写法和示例，属于文档准备。',
        22: 'call 阶段实际调用 item.runtest()，异常会重新抛出。',
        23: '无法导入 pluggy._hooks，未取得 _multicall 实现。',
        24: '历史记录中发现动态 applymarker 用法。',
        25: '检查 StoreKey 定义与存储操作，确认 xfailed_key 存放可为空的求值结果。',
        26: '旧版本示例在 funcarg 工厂中添加标记，时点早于本题的测试体。',
        27: '本机安装记录指向可编辑的 6.0.0rc2 开发版。',
        28: '检查标记构造与节点中的特殊 xfail 处理，看到空参数集用 run=False 注册标记。',
        29: '在 call 包装器 yield 后增加判断，原值为空才重算并写回。',
        30: '同一复现从 1 failed 变为 1 xfailed，支持调用后刷新这一修复。',
        32: '首项动作是新增回归测试。内层已经 XFAIL，外层因要求 reason 前缀而失败。',
        33: '调整输出断言后 80 项通过，运行时代码未变。',
        36: '改写重算时机的注释后重测，首项动作为编辑。',
    },
    '06X': {
        3: '定位到 construct 新建 Dataset，并将 DataArray 转为临时 Dataset。',
        4: '遍历 obj.variables 并按窗口重塑，坐标恢复语句在该回执中被省略。',
        6: '已有 construct 测试包含分块和窗口参数异常场景。',
        7: '查询可用版本和缓存，仅返回当前开发版号。',
        8: 'set_coords 接受已有变量名，源码注释说明按全部变量检查以保证幂等。',
        9: '下载对照版本因域名解析失败，没有拿到代码。',
        10: '同一 day 在 Dataset 中落入 data_vars，DataArray 中仍是坐标，数据值保留。',
        11: '从临时 Dataset 取出主数组后，剩余变量全作为 coords 传回，解释了两种对象的差异。',
        12: '将窗口名与原坐标名的交集改为全部原坐标名。',
        13: '修改后 Dataset 的 coords 为 day、data_vars 只含 T，DataArray 也保留 day。',
        15: '增加两种对象的回归断言，要求 day 留在坐标集合中。',
        19: '编辑工具因缺少指定的读文件步骤拒绝写入。',
        20: '补做工具要求的读取以便写入文档，即使片段已见也有实施作用。',
        22: '例行合测只有截至 45% 的进度，没有最终退出码。',
        23: '相同测试再次返回相同进度尾部，没有新诊断。',
        24: '显式取得 pytest 退出码 1，确认合测异常终止，排除仅末尾输出显示不全。',
        25: '结果文件只有 13 行，未匹配常见失败或错误字样。',
        26: '检查全文只有进度字符，没有常规断言报告或回溯。',
        27: '只跑 rolling 仍退出 1，异常无需和 coarsen 一起运行即可复现。',
        28: '禁用 cacheprovider 后仍在相同进度退出 1，排除该插件为必要条件。',
        29: '回执补充插件与收集数量，尚无具体出错用例名。',
        30: '清空 pytest 默认 addopts 后仍退出 1，排除依赖默认选项才触发的解释。',
        31: '详细进度将中断位置缩小到 test_rolling_exp_runs 的首个显示参数。',
        32: '单跑 test_rolling_exp_runs 即退出 1，排除必须依赖此前测试的解释。',
        33: '关闭捕获后出现 libgomp 创建线程失败，直接定位资源问题。',
        34: '限制 OMP 与 OpenBLAS 线程后 rolling 返回 0，1821 通过，32 跳过，4 XPASS。',
    },
    '06Y': {
        6: '定位 Coarsen.construct 以及变量重塑、Dataset 和 DataArray 的调用入口。',
        8: '看到重建时遍历所有变量，坐标恢复语句在该回执中被省略。',
        9: '构造结果 coords 为空，day 与 T 同列为数据变量，确认辅助坐标被降级。',
        11: '现有样例以 time、y 为坐标，未体现 day 这样的非同名辅助坐标。',
        12: '源码明确将原坐标与 window_dim 取交集，能解释 day 被遗漏，排除恢复全部原坐标的实现。',
        13: '给只有维度 x、没有变量 x 的 Dataset 调用 set_coords 时得到 ValueError，排除直接传任意维度名。',
        14: '先前已查看同一 construct 测试，新增前文是无关的 reduce 用例。',
        15: '重新查看第 12 步已覆盖的构造逻辑，未改动代码。',
        17: '查看测试文件导入和样例，为写回归用例做准备。',
    },
    '11Y': {
        2: '定位 recursive 开关与当前目录、子目录递归测试。',
        4: '查到 ignore_patterns 与 _ignore_paths 的传递点及配置测试。',
        5: '查看 expand_modules 返回的文件条目，回执未显示中间的过滤逻辑。',
        6: '_expand_files 调用 expand_modules 时传入三类忽略设置，排除该调用点漏传选项。',
        9: '_discover_files 的形参只有文件序列，另有 _ignore_paths 从配置赋值的位置。',
        10: '两个文件内的 import 都被注释，基线也无告警，无法判断过滤效果。',
        11: '改用实际 import 后，基线和三种忽略配置都报告 .a/foo.py 与 bar.py 的 W0611。',
        12: '查到包和普通子目录并存的测试目录，以及已有路径忽略用例。',
        13: 'astroid 的包遍历会检查 blacklist 并调用 _handle_blacklist，排除包遍历完全不处理黑名单。',
        14: '定位路径正则转换器、验证器和递归文件发现的调用位置。',
        15: '检查命令行测试的上下文和目录切换工具。',
        17: '查看 _runtest 如何接收参数并检查返回码，属于回归测试准备。',
        18: '直接比较转换结果，转义点号的模式无法匹配 .a/foo.py，未转义的 .a 可以匹配。',
        19: '将路径选项换为已验证能匹配的 .a 后仍报告 foo.py，单靠转义问题不能解释递归漏过滤。',
        20: '返回 PyLinter 与 Run 的初始化路径，继续检查配置如何进入检查流程。',
        21: '文档说明 ignore-paths 按文件路径匹配，并出现跨平台输入规范化的记录。',
    },
}
