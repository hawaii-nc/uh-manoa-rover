# Third-party files in this folder

Everything here is **three.js**, MIT licensed (see `THREE_LICENSE`), taken unmodified from
the published npm package so it can be diffed against upstream:

    npm pack three@0.170.0

The core build is `three.module.min.js` (r170). The rest are that release's
`examples/jsm/` addons, kept in their upstream folders so their relative imports resolve
without editing a single line:

| File | What it is | Used for |
|---|---|---|
| `three.module.min.js` | the library | everything |
| `OrbitControls.js` | camera controls | fly mode |
| `GLTFLoader.js` | glTF reader | the world's GLB files |
| `BufferGeometryUtils.js` | geometry helpers | merging |
| `Sky.js` | Preetham sky | the physical sky over Manoa |
| `postprocessing/Pass.js` | base class | the post chain |
| `postprocessing/EffectComposer.js` | the post chain | ambient occlusion |
| `postprocessing/RenderPass.js` | draws the scene into it | ambient occlusion |
| `postprocessing/ShaderPass.js` | runs a shader over it | ambient occlusion |
| `postprocessing/MaskPass.js` | required by EffectComposer | ambient occlusion |
| `postprocessing/GTAOPass.js` | ground-truth ambient occlusion | window reveals, galleries, contact |
| `postprocessing/OutputPass.js` | tone mapping and colour space | the composer's targets skip both |
| `shaders/CopyShader.js` | required by EffectComposer | the post chain |
| `shaders/GTAOShader.js` | the occlusion shaders | ambient occlusion |
| `shaders/PoissonDenoiseShader.js` | denoises the AO buffer | ambient occlusion |
| `shaders/OutputShader.js` | required by OutputPass | the post chain |
| `math/SimplexNoise.js` | required by GTAOPass | ambient occlusion |

To update: `npm pack three@<version>`, copy the same list across, and change the version
here. A file in this folder that is not in this table is a file nobody can audit, and a
test fails on it.
