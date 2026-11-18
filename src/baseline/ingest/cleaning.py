"""Conservative source regions over immutable normalized text."""

import re

from baseline.domain.models import SourceSegment

CLEANING_VERSION = "segments-v1"
RELATIVE_TIME = re.compile(r"(?:昨天|前天|今天|刚刚|\d+\s*(?:分钟|小时|天)前|\d{1,2}月\d{1,2}日)(?:\s.*)?$")
COMMENT_TITLE = re.compile(r"(?:精选)?留言(?:\s*\d+)?$")
BOILERPLATE = {"图片", "视频", "Image", "阅读原文", "写留言", "暂无评论", "首赞", "首评", "作者赞过", "- END -"}


def segment_text(text: str) -> list[SourceSegment]:
    lines = []
    offset = 0
    fence = None
    for line in text.splitlines(keepends=True):
        value = line.strip()
        marker = re.match(r"(`{3,}|~{3,})", value)
        in_code = fence is not None or marker is not None
        if marker:
            run = marker[0]
            if fence is None:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence) and not value[len(run):].strip():
                fence = None
        if value:
            lines.append((offset, offset + len(line), value, in_code))
        offset += len(line)
    headers = {}
    for i in range(len(lines) - 2):
        if (not any(line[3] for line in lines[i:i + 3])
                and len(lines[i + 1][2]) <= 32 and not lines[i + 1][2].isdigit()
                and not re.search(r"[。！？!?：:，,;；<>`]", lines[i + 1][2])
                and RELATIVE_TIME.fullmatch(lines[i + 2][2])):
            headers[i] = lines[i][2]
    boundary = None
    for i, (_, _, value, code) in enumerate(lines):
        if (not code and COMMENT_TITLE.fullmatch(value)
                and any(i < h <= i + 8 for h in headers)):
            boundary = i
            break
    if boundary is None and len(headers) >= 3:
        first = min(headers)
        if lines[first][0] > len(text) // 3:
            boundary = first
    result = []
    speaker = None
    header_end = -1
    body_started = False
    for i, (start, end, value, code) in enumerate(lines):
        if boundary is not None and i >= boundary:
            if i in headers:
                speaker, header_end, body_started = headers[i], i + 2, False
            elif (i > header_end and body_started and result
                  and "\n" in text[result[-1].end:start]):
                speaker = None
            if i > header_end:
                body_started = True
            kind, reason = "comment", "留言区标题或重复昵称、地区、时间结构"
        elif not code and value in BOILERPLATE:
            kind, reason = "boilerplate", "独立页面控件或媒体占位"
        elif "\ufffd" in value:
            kind, reason = "unknown", "存在无法恢复的替换字符，需核对来源编码"
        else:
            kind, reason = "body", None
        if "\ufffd" in value and reason and "替换字符" not in reason:
            reason += "；存在无法恢复的替换字符，需核对来源编码"
        if (result and kind == "comment" and result[-1].kind == kind
                and result[-1].speaker == speaker and result[-1].reason == reason):
            result[-1].end = end
        else:
            result.append(SourceSegment(start=start, end=end, kind=kind,
                                        speaker=speaker if kind == "comment" else None, reason=reason))
    return result
