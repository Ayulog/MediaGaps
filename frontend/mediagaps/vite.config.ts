import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { federation } from '@module-federation/vite'

export default defineConfig({
  base: './',
  plugins: [vue(), federation({
    name: 'MediaGaps', filename: 'assets/remoteEntry.js', dts: false,
    exposes: { './AppPage':'./src/AppPage.vue', './Page':'./src/AppPage.vue', './Config':'./src/Config.vue' },
    shared: { vue: { requiredVersion:false, import:false } },
  })],
  build: {target:'esnext', outDir:'../../plugins.v3/mediagaps/dist', emptyOutDir:false,
    cssCodeSplit:true, minify:'esbuild'},
})
