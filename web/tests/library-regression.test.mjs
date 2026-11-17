import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { jsx, jsxs } from 'react/jsx-runtime'
import { transformWithOxc } from 'vite'

const source = readFileSync(new URL('../src/library/LibraryPage.tsx', import.meta.url), 'utf8')
const component = source.slice(source.indexOf('function ClaimRow('), source.indexOf('\nfunction CaseRow('))
const compiled = await transformWithOxc(component, 'ClaimRow.tsx')
const script = compiled.code.replace(/^import .*?;\n/gm, '') + '\nClaimRow'
const ClaimRow = runInNewContext(script, {
  require: () => ({ jsx, jsxs }), EntityName() {}, label: x => x, eventStatusLabel: x => x,
})

test('陈述来源跳转携带陈述 ID，供原文定位', () => {
  const calls = []
  const claim = {
    id: 'claim-1', document_id: 'doc-1', document_title: '资料',
    subject: { text: '主体' }, predicate: '行动', object: { text: '对象' },
    modality: 'asserted', event_status: 'actual', evidence_quote: '原文',
  }
  const row = ClaimRow({ claim, onOpen: (...args) => calls.push(args) })
  const sourceLink = row.props.children[1].props.children[2].props.children[1]
  sourceLink.props.onClick()
  assert.deepEqual(calls, [['document', 'doc-1', 'claim-1']])
})
