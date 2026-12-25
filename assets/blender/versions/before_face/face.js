import * as THREE from 'three';

// The iris rotates with the eyeball. Catchlights follow the view-space
// corneal normal, so they move independently when the character looks away.
function glassEye(side) {
    return new THREE.ShaderMaterial({
        uniforms: { sideSign: { value: side } },
        vertexShader: /* glsl */ `
            #include <common>
            #include <skinning_pars_vertex>
            varying vec3 vIris, vCornea;
            void main(){
                vec3 transformed=position, objectNormal=normal;
                vIris=normal;
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                #include <skinning_vertex>
                vCornea=normalMatrix*objectNormal;
                gl_Position=projectionMatrix*modelViewMatrix*vec4(transformed,1.);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vIris, vCornea;
            uniform float sideSign;
            float spot(vec2 p,vec2 c,vec2 size) {
                return 1.-smoothstep(.6,1.,length((p-c)/size));
            }
            void main(){
                vec2 p=normalize(vIris).xy+vec2(sideSign*.072,.035);
                vec2 n=normalize(vCornea).xy;
                float r=length(p);
                float a=atan(p.y,p.x);
                float fibers=sin(a*73.+r*12.)*.074+sin(a*137.-r*3.)*.103;
                vec3 honey=mix(vec3(.039,.009,.004),vec3(.78,.315,.045),(1.-smoothstep(-.92,.55,p.y)));
                honey*=.72+fibers+.35*smoothstep(.6,.84,r);
                vec3 color=mix(vec3(.002,.001,.005),honey,smoothstep(.537,.598,r));
                color=mix(color,vec3(.052,.012,.008),smoothstep(.742,.844,r));
                color=mix(color,vec3(.88,.733,.632),smoothstep(.865,.922,r));
                color*=1.-.82*smoothstep(.49,.985,n.y);
                color=mix(color,vec3(.048,.012,.009),smoothstep(.824,.988,length(n)));
                color+=vec3(.093,.104,.147)*smoothstep(.22,.88,n.y)*(1.-smoothstep(.62,.84,r));
                color+=vec3(.94,.97,1.)*(spot(n,vec2(sideSign*.407,.38),vec2(.092,.134))
                    +.65*spot(n,vec2(-sideSign*.367,.28),vec2(.077,.089)));
                color+=vec3(.077,.089,.122)*spot(n,vec2(sideSign*.424,.399),vec2(.214,.296));
                gl_FragColor=vec4(color,1.);
                #include <colorspace_fragment>
            }
        `,
    });
}

// All features are authored on the unbound Blender mesh. Here only
// materials and the visibility of alternative expressions change.
export function styleFace(model) {
    const cocoa = new THREE.MeshStandardMaterial({ color: 0x421c1c, roughness: 0.87, envMapIntensity: 0.1 });
    const felt = new THREE.ShaderMaterial({
        vertexShader: /* glsl */ `
            #include <common>
            #include <skinning_pars_vertex>
            varying vec3 vN, vRest;
            void main(){
                vec3 transformed=position, objectNormal=normal;
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                #include <skinning_vertex>
                vN=normalMatrix*objectNormal;
                vRest=position;
                gl_Position=projectionMatrix*modelViewMatrix*vec4(transformed,1.);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vN, vRest;
            void main(){
                vec3 n=normalize(vN);
                float key=dot(n,normalize(vec3(.48,.65,.8)));
                vec3 cell=fract(floor(vRest*vec3(650.,1920.,1270.))*.1031);
                cell+=dot(cell,cell.yzx+33.33);
                float nap=fract((cell.x+cell.y)*cell.z);
                vec3 c=vec3(.375,.654,.584)*(.58+.27*key+.117*nap);
                c*=1.-.34*smoothstep(.568,.60,vRest.y);
                gl_FragColor=vec4(c,1.);
                #include <colorspace_fragment>
            }
        `,
    });
    for (const side of [-1, 1]) {
        const suffix = side > 0 ? 'L' : 'R';
        model.getObjectByName('MonsterEye_' + suffix).material = glassEye(side);
        model.getObjectByName('Muzzle_' + suffix).material = felt;
        model.getObjectByName('Brow_' + suffix).material = cocoa;
    }
    model.getObjectByName('Nose').material = new THREE.MeshStandardMaterial({
        color: 0xf15363,
        roughness: 0.25,
        envMapIntensity: 0.22,
    });
    const smile = model.getObjectByName('Smile'),
        line = model.getObjectByName('Philtrum');
    smile.material = line.material = cocoa;
    const mouth = model.getObjectByName('MonsterHappyMouth');
    const tongue = model.getObjectByName('MonsterTongue');
    const pout = model.getObjectByName('MonsterSadMouth');
    mouth.material = new THREE.MeshStandardMaterial({
        color: 0x45101b,
        roughness: 0.96,
        envMapIntensity: 0.1,
    });
    tongue.material = new THREE.MeshStandardMaterial({
        color: 0xff626b,
        roughness: 0.68,
        envMapIntensity: 0.24,
    });
    pout.material = cocoa;
    const open = model.getObjectByName('HappyMouth'),
        frown = model.getObjectByName('SadMouth');
    const lids = ['L', 'R'].flatMap((s) =>
        ['Top', 'Bot'].map((part) => {
            const name = 'Eyelid' + part + '_' + s;
            const bone = model.getObjectByName(name);
            return { bone, mesh: model.getObjectByName('Monster' + name), rest: bone.quaternion.clone() };
        })
    );
    const tears = ['L', 'R'].map((s) => model.getObjectByName('MonsterTear_' + s));
    return () => {
        const sad = frown.scale.x,
            joy = open.scale.x;
        for (const { bone, mesh, rest } of lids) mesh.visible = bone.quaternion.angleTo(rest) > 0.34;
        mouth.visible = tongue.visible = joy > 0.08;
        pout.visible = sad > 0.1;
        smile.visible = sad < 0.4 && joy < 0.4;
        line.visible = joy < 0.45;
        for (const tear of tears) tear.visible = sad > 0.05;
    };
}
