import { M as MediaGaps__mf_v__runtimeInit__mf_v__, a as index_cjs } from './MediaGaps__mf_v__runtimeInit__mf_v__-DJXEeUlG.js';

// dev uses dynamic import to separate chunks
    
    const {loadShare} = index_cjs;
    const {initPromise} = MediaGaps__mf_v__runtimeInit__mf_v__;
    const res = initPromise.then(_ => loadShare("vue", {
    customShareInfo: {shareConfig:{
      singleton: false,
      strictVersion: false,
      requiredVersion: "^3.5.22"
    }}}));
    const exportModule = await res.then(factory => factory());
    var MediaGaps__loadShare__vue__loadShare__ = exportModule;

const _export_sfc = (sfc, props) => {
  const target = sfc.__vccOpts || sfc;
  for (const [key, val] of props) {
    target[key] = val;
  }
  return target;
};

export { MediaGaps__loadShare__vue__loadShare__ as M, _export_sfc as _ };
