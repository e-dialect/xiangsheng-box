// Small synthetic family shared by the calculator and its H5 collection entry.
export default function kinshipFixture() {
  return {
    selfId: 'me',
    nodes: [
      {
        id: 'me', label: '自己', relations: { fa: 'father', zi: 'son', nv: 'daughter' },
      },
      {
        id: 'father',
        label: '父亲',
        concept_code: 'kin-father',
        terms: [{ text: '爸爸' }],
        relations: { fa: 'grandfather', zi: 'brother', nv: 'sister' },
      },
      {
        id: 'son',
        label: '儿子',
        terms: [{ text: '儿' }],
        relations: { zi: 'grandson', nv: 'granddaughter' },
      },
      { id: 'daughter', label: '女儿', terms: [{ text: '闺女' }] },
      { id: 'grandfather', label: '祖父' },
      { id: 'grandson', label: '孙子' },
      { id: 'granddaughter', label: '孙女' },
      { id: 'brother', label: '兄弟' },
      { id: 'sister', label: '姐妹' },
    ],
  };
}
