import { i as init_1, M as MediaGaps__mf_v__runtimeInit__mf_v__ } from './MediaGaps__mf_v__runtimeInit__mf_v__-DJXEeUlG.js';
import exposesMap from './virtualExposes-CoImpOXR.js';
import './preload-helper-D5QYaGzd.js';

const usedShared = {
      
          "vue": {
            name: "vue",
            version: "3.5.22",
            scope: ["default"],
            loaded: false,
            from: "MediaGaps",
            async get () {
              {
                throw new Error(`Shared module '${"vue"}' must be provided by host`);
              }
            },
            shareConfig: {
              singleton: false,
              requiredVersion: "^3.5.22",
              import: false,
            }
          }
        
    };
      const usedRemotes = [
      ];

const initTokens = {};
  const shareScopeName = "default";
  const mfName = "MediaGaps";
  async function init(shared = {}, initScope = []) {
    const initRes = init_1({
      name: mfName,
      remotes: usedRemotes,
      shared: usedShared,
      plugins: [],
      shareStrategy: 'version-first'
    });
    // handling circular init calls
    var initToken = initTokens[shareScopeName];
    if (!initToken)
      initToken = initTokens[shareScopeName] = { from: mfName };
    if (initScope.indexOf(initToken) >= 0) return;
    initScope.push(initToken);
    initRes.initShareScopeMap('default', shared);
    try {
      await Promise.all(await initRes.initializeSharing('default', {
        strategy: 'version-first',
        from: "build",
        initScope
      }));
    } catch (e) {
      console.error(e);
    }
    MediaGaps__mf_v__runtimeInit__mf_v__.initResolve(initRes);
    return initRes
  }

  function getExposes(moduleName) {
    if (!(moduleName in exposesMap)) throw new Error(`Module ${moduleName} does not exist in container.`)
    return (exposesMap[moduleName])().then(res => () => res)
  }

export { getExposes as get, init };
