"""Summarize the local cleanup receipt; no remote access."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
d = json.loads((ROOT / 'cleanup-final.json').read_text(encoding='utf-8'))
gib = 2**30
before = d['before']['/']
after = d['after']['/']
text = '\n'.join([
    'LongHorizonTerminalBench 历史快照镜像清理结果',
    f'完成时间：{d["time"]}',
    '授权范围：2026-10-14 用户明确批准的 A 类历史 LHTB 快照镜像。',
    f'审批清单：{d["approved"]:,} 个；通过现场校验：{d["eligible"]:,} 个。',
    f'成功删除：{d["deleted"]:,} 个；删除时已不存在：{d["already_absent"]:,} 个；仍在服务器：{d["remaining_approved"]:,} 个。',
    f'全机镜像数量：{d["total_images_before"]:,} → {d["total_images_after"]:,}。',
    f'系统盘已用空间净减少：{d["used_space_reduction_bytes"]/gib:.3f} GiB ({d["used_space_reduction_bytes"]:,} 字节)。',
    f'系统盘普通用户可用空间：{before["available"]/gib:.3f} → {after["available"]/gib:.3f} GiB。',
    f'系统盘已用空间：{before["used"]/gib:.3f} → {after["used"]/gib:.3f} GiB。',
    f'数据盘已用空间：{d["before"]["/mnt/sdb"]["used"]/gib:.3f} → {d["after"]["/mnt/sdb"]["used"]/gib:.3f} GiB。',
    '空间数字为清理前后 statvfs 的净变化；共享服务器其他并发写入或删除可能影响这一差值。',
    '先通过 Docker 精确镜像 ID 删除；随后比对精确引用及不可变摘要，通过 containerd 批量删除 A。临时助手已移除。',
    '未删除实验目录、代码、日志、评分结果、基础镜像、原有容器或卷；其他镜像引用及摘要已复核保留。',
    '未执行全局 prune。',
    '额外同步回收检查被自动审批拒绝，原因是可能回收其他用户的未引用资源；该检查未执行。随后仅做只读复核，系统盘空间稳定，原有两个容器均保留。',
    f'跳过项：{json.dumps(d["skipped"], ensure_ascii=False)}',
    '完整回执：本目录 cleanup-*.jsonl、tag-delete-test.jsonl、owner-prune-test.jsonl、native-cleanup.jsonl；最终机器可读结果：cleanup-final.json。',
]) + '\n'
(ROOT / '清理结果.txt').write_text(text, encoding='utf-8')
print(text)
