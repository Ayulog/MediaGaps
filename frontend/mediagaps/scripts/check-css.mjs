import fs from 'node:fs'
import path from 'node:path'
const dir=path.resolve('../../plugins.v3/mediagaps/dist/assets')
for(const name of fs.readdirSync(dir).filter(x=>x.endsWith('.css'))){
  const css=fs.readFileSync(path.join(dir,name),'utf8')
  if(/(?:^|})\s*(?:html|body|:root|\*|\.v-|\.mdi-)[^{]*\{/m.test(css))throw new Error(`Global CSS leak: ${name}`)
  if(!css.includes('[data-v-'))throw new Error(`Unscoped CSS: ${name}`)
}
console.log('Federation CSS scope check passed')
