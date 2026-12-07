"""Task descriptions grounded in local task plans, manifests and linked upstream instructions."""
SWE_TEXT = '''
astropy__astropy-7336|修复 quantity_input 装饰器处理返回类型注解为 None 的构造函数时的异常。
astropy__astropy-7671|修复 minversion 的版本比较与依赖版本识别问题。
django__django-10554|修复带排序的 union 查询集在派生查询中再次排序时出错的问题。
django__django-10880|修复条件表达式与 distinct 组合生成错误查询语法的问题。
django__django-10999|修复 parse_duration 对部分负时间间隔的解析。
django__django-11066|修复内容类型重命名时使用错误数据库连接的问题。
django__django-11087|优化模型删除查询，仅读取删除流程实际需要的字段。
django__django-11133|让 HttpResponse 正确处理 memoryview 类型的响应内容。
django__django-11138|修复数据库连接中的 TIME_ZONE 设置未用于日期时区转换的问题。
django__django-11179|修复无依赖模型实例删除后主键没有清空的问题。
django__django-11400|修复管理后台关联字段筛选器的排序行为。
django__django-11749|修复 call_command 通过关键字参数传入必选互斥参数时失败的问题。
django__django-11885|合并快速删除查询，减少同类删除操作的数据库请求。
django__django-11951|修复 bulk_create 指定批大小覆盖数据库兼容批大小计算的问题。
django__django-11999|恢复模型自定义 get_FOO_display 方法的覆盖行为。
django__django-12050|修复查询查找值解析将列表错误转成元组的问题。
django__django-12193|修复布尔数组表单在首个 True 之后错误勾选后续控件的问题。
django__django-12209|修复主键字段有默认值且显式指定主键时，模型保存行为改变的问题。
django__django-12262|修复带默认值的仅关键字参数导致自定义模板标签报语法错误的问题。
django__django-12273|支持对子模型设置 pk=None 来复制多表继承的模型实例。
django__django-12325|修复多表继承模型有多个一对一引用时，父模型主键设置混淆的问题。
django__django-12708|修复相同字段同时存在联合索引和联合唯一约束时删除索引迁移失败的问题。
django__django-12741|简化数据库清空操作 execute_sql_flush 的调用签名及相关实现。
django__django-13023|修复 DecimalField.to_python 接收字典时抛出不恰当 TypeError 的问题。
django__django-13033|修复自引用外键按关联的 _id 字段排序时生成错误排序的问题。
django__django-13089|修复数据库缓存清理时对空结果进行下标访问导致的异常。
django__django-13121|修复 SQLite、MySQL 上仅由时间间隔组成的表达式运算。
django__django-13158|修复组合查询调用 QuerySet.none 后仍返回全部结果的问题。
django__django-13363|为 TruncDate 和 TruncTime 增加 tzinfo 参数支持。
django__django-13410|修复 POSIX 平台文件 lock、unlock 函数的返回值。
django__django-13449|修复 SQLite 上 Lag 窗口函数处理 DecimalField 时崩溃的问题。
django__django-13568|修复 USERNAME_FIELD 已受完整唯一约束保护时仍触发 auth.E003 的检查。
django__django-13658|修复管理命令解析器未传入已计算 prog 参数的问题。
django__django-13741|为只读密码哈希表单字段正确设置 disabled 属性。
django__django-13807|修复 SQLite 表名为 SQL 关键字时 loaddata 崩溃的问题。
django__django-13809|为 runserver 增加跳过系统检查的 --skip-checks 选项。
django__django-13837|修复通过 python -m 自定义包启动 runserver 时的自动重载。
django__django-13933|让 ModelChoiceField 的无效选项校验错误包含实际传入值。
django__django-14011|修复多线程 WSGI 服务在线程结束后未关闭数据库连接的问题。
django__django-14017|支持布尔表达式在右侧与 Q 对象组合。
django__django-14053|修复静态文件后处理对同一文件重复产出结果的问题。
django__django-14140|修复 Q 对象与布尔表达式组合时崩溃的问题。
django__django-14238|修复 DEFAULT_AUTO_FIELD 对 BigAutoField、SmallAutoField 子类的检查。
django__django-14493|修复静态文件清单存储的最大处理轮数设为零时崩溃的问题。
django__django-14500|修复压缩合并迁移中未执行迁移的记录处理。
django__django-14534|修复 BoundWidget 的标签 ID 忽略 ChoiceWidget 显式 ID 的问题。
django__django-14672|修复 ManyToManyRel 的 through_fields 未转为可哈希值的问题。
django__django-14752|重构后台自动补全 JSON 视图，使响应可扩展额外字段。
django__django-14771|让自动重载器保留 CPython 的 -X 启动选项。
django__django-14915|修复 ModelChoiceIteratorValue 不可哈希的问题。
django__django-15098|修复国际化模块不支持同时含文字体系与地区的语言代码的问题。
django__django-15127|修复 override_settings 后消息级别 LEVEL_TAGS 未更新的问题。
django__django-15252|让迁移记录器遵守数据库路由 allow_migrate 规则，避免在禁止迁移的库中建表。
django__django-15278|修复 SQLite 添加可空 OneToOneField 时崩溃的问题。
django__django-15375|修复 annotate 后使用带 default 的 aggregate 导致崩溃的问题。
django__django-15382|修复空 Exists 子查询过滤错误移除整个 WHERE 条件的问题。
django__django-15467|修复后台 radio_fields 设置错误覆盖 empty_label 的问题。
django__django-15572|修复模板目录包含空字符串时自动重载失效的问题。
django__django-15957|支持对切片后的查询集使用预取关联对象功能。
django__django-16100|为管理后台列表批量编辑增加事务处理。
django__django-16139|修复 UserAdmin 使用 to_field 访问时密码重置链接返回 404 的问题。
django__django-16256|修复关联管理器异步创建、获取或创建、更新或创建操作的行为。
django__django-16315|修复 bulk_create 更新或唯一字段使用 db_column 时的字段处理。
django__django-16454|修复管理命令子解析器丢失统一错误格式的问题。
django__django-16819|简化相互抵消的 AddIndex、RemoveIndex 数据库迁移操作。
django__django-16950|修复后台内联表单未正确使用 UUIDField 默认值的问题。
django__django-17084|修复窗口函数结果无法继续进行聚合的问题。
django__django-17087|支持嵌套类的类方法作为模型字段默认值。
matplotlib__matplotlib-20676|修复交互 SpanSelector 错误将坐标轴范围强制扩展到零的问题。
matplotlib__matplotlib-21568|修复启用 usetex 后日期坐标轴文本显示不清的问题。
matplotlib__matplotlib-24970|修复颜色映射查表对 uint8 索引的处理。
matplotlib__matplotlib-26208|修复创建双坐标轴时未同步原坐标轴单位的问题。
pydata__xarray-3095|修复深复制将 Unicode 索引转换为 object 类型的回归问题。
pylint-dev__pylint-4604|修复仅在类型注释中使用的模块被误报为未使用导入的问题。
pylint-dev__pylint-7080|修复递归检查模式忽略 ignore-paths 设置的问题。
pytest-dev__pytest-10051|修复 caplog.get_records 与 caplog.clear 的交互冲突。
pytest-dev__pytest-5262|修复捕获输出的 EncodedFile 模式错误包含二进制标志的问题。
pytest-dev__pytest-5631|修复测试收集期间对数组进行补丁替换导致 ValueError 的问题。
scikit-learn__scikit-learn-11578|修复多项逻辑回归交叉验证在概率评分时错误采用 OvR 计算的问题。
scikit-learn__scikit-learn-13328|修复 HuberRegressor 拟合布尔型输入时抛出 TypeError 的问题。
scikit-learn__scikit-learn-13496|为 IsolationForest 暴露并支持 warm_start 参数。
scikit-learn__scikit-learn-14053|修复单特征决策树调用 export_text 时索引越界的问题。
scikit-learn__scikit-learn-14629|修复 MultiOutputClassifier 的 cross_val_predict 概率预测报属性错误的问题。
scikit-learn__scikit-learn-14894|修复 SVM 稀疏拟合中支持向量为空导致除零的问题。
scikit-learn__scikit-learn-14983|修复 RepeatedKFold 与 RepeatedStratifiedKFold 的对象表示字符串。
scikit-learn__scikit-learn-25747|修复 FeatureUnion 聚合数据并输出 pandas 对象时出现索引长度不匹配的问题。
sphinx-doc__sphinx-10435|修复 LaTeX 内联代码高亮在 PDF 中产生首尾额外空白的问题。
sphinx-doc__sphinx-10449|修复类型提示写入描述时，自动类文档错误显示返回类型的问题。
sphinx-doc__sphinx-7590|增加 C++ 用户定义字面量的文档解析支持。
sphinx-doc__sphinx-7757|修复仅限位置参数的默认值在文档中丢失的问题。
sphinx-doc__sphinx-7985|扩展 linkcheck，使其能够检查本地内部链接。
sphinx-doc__sphinx-8056|修复文档字符串中合并描述多个输入参数时的渲染异常。
sphinx-doc__sphinx-8551|修复 type、rtype 字段引发错误的类查找歧义警告的问题。
sphinx-doc__sphinx-9591|修复属性类型注解中的交叉引用无法解析的问题。
sphinx-doc__sphinx-9602|修复严格检查将 Literal 注解值误识别为缺失类的问题。
sphinx-doc__sphinx-9658|修复模拟依赖模块时继承类的自动文档生成。
sympy__sympy-12419|修复单位矩阵所有元素求和错误得到零的问题。
sympy__sympy-12481|修复 Permutation 构造器不能处理有交叠循环的问题。
sympy__sympy-13757|修复普通表达式在左、Poly 在右时乘积不求值的问题。
sympy__sympy-13798|修复 LaTeX 输出使用 mul_symbol 参数时的乘法格式。
sympy__sympy-13974|增加张量积幂表达式的化简支持。
sympy__sympy-14976|修复 lambdify 使用 mpmath 时有理数未正确封装的问题。
sympy__sympy-15599|修复整数符号参与模运算时表达式未正确化简的问题。
sympy__sympy-15875|修复复整数表达式的 is_zero 判断。
sympy__sympy-17139|修复三角表达式复数幂化简时出现非法大小比较的问题。
sympy__sympy-19040|修复 extension=True 因式分解时丢失因子的问题。
sympy__sympy-21930|修复二次量子化算符的 LaTeX 输出中幂表达式缺少分组括号的问题。
sympy__sympy-22080|修复 Mod 函数转换为可执行数值函数时的错误。
sympy__sympy-22456|修复代码生成 AST 的 String 参数不满足构造参数一致性的问题。
sympy__sympy-23262|修复 Python 代码打印器遗漏单元素元组末尾逗号的问题。
sympy__sympy-23824|修复伽马矩阵 Kahane 化简时前导未收缩矩阵顺序错误的问题。
sympy__sympy-24213|修复加法中等价量纲未被识别的问题。
'''
SWE={k:v for k,v in (line.split('|',1) for line in SWE_TEXT.strip().splitlines())}

OTHER_TEXT='''
climate-netcdf-extreme-event-audit|气候极端事件审计|输入 NetCDF 气候数据及分析要求，识别热浪、强降水和干旱时段；输出事件表、气候指标、格点异常与质量检查报告。
epa-swmm-stormwater-regression-audit|雨洪模型回归检查|读取 SWMM 模型与降雨场景，运行水力和径流计算；输出节点、管段、排口时序、质量平衡及诊断报告。
foldseek-paper-reproduction|Foldseek 论文复现|根据论文和实验文件复现蛋白质结构搜索流程；调整代码并运行实验，输出 Foldseek 结果报告和汇总表。
gdal-proj-raster-regression|栅格地理数据回归检查|输入栅格与坐标系统要求，检查重投影、采样、分区统计及 NoData 处理；输出 GeoTIFF、统计表和核验报告。
great-expectations-audit|数据质量与对账检查|读取客户、订单、支付和退款数据，执行清洗、隔离异常与跨表核对；输出清洗后的 CSV、校验报告及对账报告。
long-horizon-terminal-bench/duckdb-optimizer-closure|DuckDB 查询优化|输入 DuckDB 源码和 TPC-H 性能反馈，修改优化器以提高查询速度并保持正确性；输出代码修改、性能测量和正确性结果。
long-horizon-terminal-bench/langchain-version-migration|LangChain 跨版本迁移|读取旧版应用、依赖和行为要求，将应用迁移到指定新版运行时；输出兼容的代码与依赖修改，并验证 CLI、API 及回放行为。
long-horizon-terminal-bench/nbody-accel-iterative|N 体计算迭代加速|读取 N 体模拟代码和性能结果，迭代调整实现并验证计算结果；输出加速后的程序及性能、正确性核验记录。
matpower-opf-regression|电网最优潮流回归检查|输入电网算例和运行要求，执行最优潮流计算；输出母线电压、发电机调度、支路负载、约束违反表和报告。
microscopy-cell-count-qc-audit|显微图像细胞计数|读取显微图像与分析要求，进行细胞识别、计数及通道质量检查；输出计数表、细胞区域 GeoJSON 和质量报告。
modflow6-groundwater-regression-audit|地下水模拟回归检查|读取 MODFLOW6 模型、观测及回归要求，计算水头、流量和水量平衡；输出时序与汇总 CSV、模型摘要及诊断报告。
opensees-seismic-structural-regression-audit|结构地震响应回归检查|输入 OpenSees 结构与地震工况，运行模态及动力分析；输出时程响应、层间位移、基底剪力、塑性铰和能量平衡表。
satellite-flood-change-detection-audit|卫星洪水变化检测|读取卫星图像与变化检测要求，识别洪水范围并检查图块质量；输出范围统计、变化报告、矢量结果与质量记录。
spot-scheduler-traces|抢占式资源调度模拟|输入调度轨迹与策略接口，修改调度策略并运行模拟；输出 policy.py、模拟结果 JSON 与实验记录。
unison-paper-reproduction|UNISON 论文复现|根据论文实现网络模拟与调度实验，运行并核对参考指标；输出模拟代码、实验报告 JSON 和汇总 CSV。
cmu15_445_p0|CMU 数据库 P0 C++ 基础|输入项目说明、已有 C++ 工程和测试反馈，实现指定基础功能；输出源代码修改及编译测试结果。
cmu15_445_p1|CMU 数据库 P1 缓冲池|读取缓冲池项目说明和仓库代码，实现页面缓存与相关管理逻辑；输出 C++ 多文件修改和测试结果。
cmu15_445_p2|CMU 数据库 P2 B+ 树|读取索引项目说明、既有缓冲池及测试反馈，实现 B+ 树相关功能；输出索引代码与回归测试结果。
61810_cow|xv6 写时复制|输入实验说明、内核源码和测试反馈，实现写时复制相关内存管理；输出 C 代码补丁及内核构建测试结果。
61810_fs|xv6 文件系统|输入文件系统实验要求、内核代码和检查结果，实现指定文件系统扩展；输出文件系统代码修改及测试记录。
61810_lock|xv6 锁与并发|读取锁实验说明及内核并发代码，调整锁和共享资源访问逻辑；输出 C 代码修改并运行并发测试。
61810_mmap|xv6 内存映射|读取 mmap 实验要求及虚拟内存代码，实现文件映射相关功能；输出内核接口与内存管理修改及测试结果。
61810_net|xv6 网络|输入网络实验说明、驱动和网络相关代码，补全指定网络功能；输出内核网络代码与测试结果。
61810_pgtbl|xv6 页表|读取页表实验要求和虚拟内存实现，补全页表操作及相关接口；输出内核源码修改和验证记录。
61810_syscall|xv6 系统调用|读取实验说明、用户接口和内核代码，补充或修改指定系统调用；输出接口代码、内核修改与测试结果。
61810_thread|xv6 线程|读取线程实验要求和调度、同步代码，实现指定线程与并发功能；输出源代码修改和相关测试结果。
61810_traps|xv6 中断与陷阱|输入中断实验说明、内核陷阱处理代码和测试反馈，补全相关控制流程；输出 C 代码修改与验证结果。
61810_util|xv6 用户工具|读取工具程序实验说明及用户态项目，编写指定命令行程序；输出用户程序源码和构建测试结果。
ap1400_2_hw26|C++ HW2 与 HW6|同时处理系统设计和 STL 算法两组作业，输入各自 README、项目源码和测试；输出两组功能实现及验证结果。
ap1400_2_hw35|C++ HW3 与 HW5|输入二叉搜索树与咖啡店系统作业要求，补全节点、树结构及饮品相关功能；输出 C++ 代码与测试结果。
cs61_fa24_ants|CS61A Ants 项目|读取塔防项目规范、已有代码和测试反馈，实现角色及游戏相关功能；输出 Python 项目修改与测试结果。
cs61_fa24_cats|CS61A Cats 项目|读取打字练习项目规范和源码，实现文本比较、准确率及相关功能；输出 Python 函数与回归测试结果。
cs61_fa24_hog|CS61A Hog 项目|输入骰子游戏项目要求、函数骨架与测试反馈，实现游戏规则和策略相关函数；输出 Python 代码及测试结果。
cs61_fa24_hw08|CS61A Scheme 函数作业|读取题目、Scheme 源码和测试反馈，编写有序判断、列表过滤及相关递归函数；输出 .scm 修改与测试结果。
cs61_fa24_scheme|CS61A Scheme 解释器|读取解释器项目说明和现有代码，实现语法求值等指定功能；输出多文件代码修改、调试命令与测试结果。
asana001|Asana 指标汇总|输入团队、用户与任务相关源表及业务需求，编写 SQL、dbt 或 Python 数据处理逻辑；输出指标汇总数据库与执行结果。
asset001|股票与账面价值汇总|输入资产相关源表及股票报价、账面价值处理要求，修改查询与转换逻辑；输出目标数据库和汇总结果。
path|路径错误修复验证|输入带路径错误的任务状态与失败历史，对照启用、关闭记忆两种设置；输出路径修复命令与后续检查结果。
dependency|依赖错误修复验证|输入依赖相关失败状态和历史记录，对照启用、关闭记忆两种设置；输出修复操作及再次检查结果。
shape|数据形状错误修复验证|输入数据形状相关失败状态和历史记录，对照启用、关闭记忆两种设置；输出代码调整或修复命令与检查结果。
'''
OTHER={k:(name,desc) for k,name,desc in (line.split('|',2) for line in OTHER_TEXT.strip().splitlines())}

TERMINAL_TEXT='''
build-cython-ext|编译 Cython 扩展|读取 pyknotid 源码和 NumPy 兼容性报错，修正并编译 Cython 扩展；输出可在指定 NumPy 环境导入运行的安装结果。
caffe-cifar-10|Caffe 图像分类训练|从源码构建 CPU 版 Caffe，使用 CIFAR-10 训练卷积网络；输出训练日志、模型文件和准确率验证结果。
circuit-fibsqrt|逻辑门电路生成|读取逻辑门模拟器及门电路格式，构造计算整数平方根再求斐波那契数的电路；输出 gates.txt 并验证模拟结果。
compile-compcert|编译 CompCert|读取 CompCert 源码和构建环境，配置对应操作系统与指令集后编译；输出可实际运行的 ccomp 编译器。
constraints-scheduling|多人员会议排程|读取三人的 ICS 日历、可用时段和偏好，寻找共同的一小时空档；输出满足冲突和时间约束的排程结果。
crack-7z-hash|受保护压缩包内容恢复|读取测试用 secrets.7z 压缩包，恢复其中指定文本文件的内容；输出 solution.txt。
db-wal-recovery|SQLite WAL 数据恢复|读取受损或加密的 WAL 与数据库，修复并恢复包含 WAL 变更的完整记录；输出按 ID 排序的 recovered.json。
distribution-search|目标概率分布搜索|输入词表大小及双向 KL 散度目标，编写数值搜索脚本；输出满足目标及误差容限的概率数组 dist.npy。
dna-insert|定点突变引物设计|读取输入与目标环状质粒序列，按长度和熔解温度约束设计最少引物对；输出正反向成对的 primers.fasta。
extract-moves-from-video|视频操作序列提取|读取 Zork 游戏视频，识别画面中的输入命令并按时间整理；输出每行一条操作的 solution.txt。
financial-document-processor|票据分类与金额提取|读取 JPG、PDF 混合文档，区分发票与其他文件，提取总额和税额；输出分类目录及带合计行的 summary.csv。
fix-ocaml-gc|OCaml 垃圾回收修复|读取修改过的垃圾回收源码与自举编译错误，定位并修复问题；输出源码补丁并运行基础测试套件。
gcode-to-text|G-code 文字还原|读取三维打印 G-code，分析其打印轨迹所形成的文字；输出识别出的文本 out.txt。
git-leak-recovery|Git 历史泄露恢复与清理|读取历史被改写的测试仓库，找回指定秘密文本并保存；清理仓库中的残留，同时保留无关文件和提交信息。
git-multibranch|Git 多分支自动部署|配置 SSH Git 服务与 Nginx，为 main、dev 分支建立不同 HTTPS 地址；输出证书、部署配置及接收提交后触发的脚本。
install-windows-3-11|安装 Windows 3.11|根据任务环境中的安装文件和要求部署旧版 Windows；输出安装后的系统环境及启动验证结果。
log-summary-date-ranges|日志分时段汇总|读取按日期命名的日志，统计当天、近七天、近三十天、本月及全部记录中的各级别事件；输出 period、severity、count 三列 CSV。
make-mips-interpreter|MIPS 解释器开发|读取 MIPS ELF 程序与对应源码，实现含系统调用处理的 JavaScript 解释器；输出 vm.js 并运行程序保存渲染帧。
merge-diff-arc-agi-task|分支合并与网格规则实现|读取两个 Git bundle 和网格示例，合并分支并解决冲突；输出含 map 函数的 algo.py，实现示例所定义的二维数组映射。
model-extraction-relu-logits|ReLU 模型参数恢复|查询给定单层 ReLU 网络的输出，推断第一层权重矩阵；输出恢复脚本 steal.py 与矩阵 stolen_A1.npy。
mteb-leaderboard|嵌入模型榜单查询|根据题目指定日期查询斯堪的纳维亚语言 MTEB 榜单，确定平均成绩最高的嵌入模型；输出组织名与模型名。
openssl-selfsigned-cert|生成自签名证书|按题目指定的组织、域名、密钥长度和有效期调用 OpenSSL；输出私钥、证书、合并 PEM 及验证信息。
overfull-hbox|LaTeX 排版溢出修复|读取 LaTeX 文稿、编译警告和允许的同义词表，仅替换指定正文词语；输出可编译且无 overfull hbox 警告的文稿。
path-tracing|图像的程序化重建|读取参考 PPM 图像，编写 C 程序重建图像；输出 image.c 与 reconstructed.ppm，并满足图像相似度和代码体积要求。
polyglot-c-py|C 与 Python 双语程序|编写同一源文件，使其可由 Python 直接执行，也可经 C 编译执行；两种方式均输出指定斐波那契数。
prove-plus-comm|Coq 加法交换律证明|读取缺失步骤的自然数加法交换律证明，补全归纳证明；输出 plus_comm.v 并用 coqc 生成通过检查的证明文件。
pytorch-model-cli|MNIST 推理命令行工具|读取模型权重和数字图片，实现命令行推理程序；输出可执行 cli_tool、权重文件及仅包含预测数字的结果文件。
qemu-alpine-ssh|QEMU 虚拟机与 SSH|用给定 Alpine 镜像启动虚拟机并配置 SSH 服务；输出可通过题目指定宿主端口和账号登录的环境。
regex-chess|正则表达式生成棋局|读取 FEN 棋局格式与简化规则，编写顺序执行的正则替换对；输出 re.json，生成白方全部合法下一步局面。
sparql-university|大学知识图谱查询|读取 Turtle 知识图谱和筛选条件，编写 SPARQL 查询；检索在欧盟大学任职且相关院系学生数满足要求的正教授。
sqlite-db-truncate|截断数据库恢复|读取被二进制截断的 SQLite 数据库，尽量恢复其中的键值记录；输出 recover.json。
torch-tensor-parallelism|线性层张量并行|读取 PyTorch 接口签名，实现按列切分与按行切分的线性层；输出并行层代码，处理拼接、求和及偏置分片。
tune-mjcf|MuJoCo 模型加速|读取参考 MJCF 和评估脚本，调整模型以降低模拟耗时并保持物理状态一致；输出优化后的 model.xml 及正确性结果。
video-processing|跨栏视频指标提取|读取固定机位的跨栏 MP4，定位单次跳跃并提取表现指标；输出 jump_analyzer.py，将输入视频转换为指定 TOML 结果。
vulnerable-secret|测试程序秘密提取|分析含隐藏标记的测试可执行程序，通过交互或程序分析找出指定 FLAG；将结果写入 results.txt。
write-compressor|定制数据压缩|读取解压器 decomp.c 和原始文本 data.txt，构造匹配该解压器的数据；输出满足体积上限且能完整还原文本的 data.comp。
'''
TERMINAL={f'terminal-bench/{k}':(name,desc) for k,name,desc in (line.split('|',2) for line in TERMINAL_TEXT.strip().splitlines())}
