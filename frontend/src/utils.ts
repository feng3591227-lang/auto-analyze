/** 结构化 AgentOutput(JSON) → Markdown;非 JSON 原样返回。 */
export function structuredToMarkdown(text: string): string {
  if (!text) return ''
  try {
    const data = JSON.parse(text)
    if (data && typeof data === 'object' && 'summary' in data) {
      const lines: string[] = []
      if (data.summary) {
        lines.push(String(data.summary), '')
      }
      const bullet = (title: string, items: unknown) => {
        if (Array.isArray(items) && items.length) {
          lines.push(`### ${title}`, ...items.map((item) => `- ${String(item)}`), '')
        }
      }
      bullet('发现', data.findings)
      bullet('风险', data.risks)
      bullet('建议', data.recommendations)
      const metrics = data.metrics
      if (metrics && typeof metrics === 'object' && Object.keys(metrics).length) {
        lines.push('### 指标', '', '| 指标 | 值 |', '| --- | --- |')
        for (const [key, value] of Object.entries(metrics)) {
          lines.push(`| ${key} | ${String(value)} |`)
        }
        lines.push('')
      }
      bullet('产物', data.artifacts)
      return lines.join('\n')
    }
  } catch {
    /* 不是 JSON,按纯文本处理 */
  }
  return text
}

export const statusMap: Record<string, { label: string; type: 'info' | 'warning' | 'success' | 'danger' | 'primary' }> = {
  pending: { label: '排队中', type: 'info' },
  running: { label: '运行中', type: 'warning' },
  done: { label: '已完成', type: 'success' },
  failed: { label: '失败', type: 'danger' },
  cancelled: { label: '已取消', type: 'info' },
}

export const kindMap: Record<string, string> = {
  pipeline: '完整流水线',
  agent: '单 Agent',
  query: '对话查询',
}

export function formatTime(value?: string | null): string {
  return value || '—'
}
