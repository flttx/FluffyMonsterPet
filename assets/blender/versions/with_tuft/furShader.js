import * as THREE from 'three';

// Shared linear-light palette. Bind-space landmarks prevent texture swimming
// and keep the undercoat and the strands the same colour across UV islands.
const plush = /* glsl */ `
uniform float uBlushAmount;
uniform vec3 uKeyLightDir;
uniform vec3 uRimLightDir;

float sq(float x) { return x*x; }
float bell(float x) { return exp(-x*x); }
vec3 pigment(vec3 p,vec3 base) {
    float front=smoothstep(.06,.15,p.z);
    float eye=length(vec2(abs(p.x)-.106,p.y-.641));
    float cheek=length(vec2(abs(p.x)-.16,p.y-.578));
    base=mix(base,vec3(1.,.132,.177),front*(1.-smoothstep(.032,.06,cheek))*uBlushAmount);
    base*=1.+.11*smoothstep(.46,.63,p.y);
    return base*(1.-.73*front*(1.-smoothstep(.043,.083,eye)));
}

vec3 illuminate(vec3 p,vec3 N,vec3 V,vec3 dye) {
    float key=clamp((dot(N,uKeyLightDir)+.36)/1.36,0.,1.);
    float rim=max(0.,dot(N,uRimLightDir));
    float grazing=1.-clamp(dot(N,V),0.,1.);
    float neck=bell((p.y-.447)/.029)*(1.-smoothstep(.17,.254,abs(p.x)));
    float socket=bell((abs(p.x)-.218)/.029)*bell((p.y-.33)/.092);
    float ao=(1.-.49*neck)*(1.-.39*socket)*mix(.64,1.,smoothstep(.01,.14,p.y));
    vec3 ambient=mix(vec3(.215,.181,.15),vec3(.32,.37,.42),.5+.5*N.y);
    vec3 light=ambient + vec3(.76,.719,.687)*key + vec3(.42,.445,.46)*rim;
    vec3 bounce=vec3(.094,.091,.086)*max(-N.y,0.);
    return (dye*(light+bounce)+vec3(1.,.894,.69)*sq(grazing)*(.03+.56*rim))*ao;
}
`;

export function createUndercoat(uniforms) {
    return new THREE.ShaderMaterial({
        uniforms,
        vertexShader: /* glsl */ `
            varying vec3 vRest, vNormal, vWorld, vDye;
            attribute vec4 color;
            #include <common>
            #include <morphtarget_pars_vertex>
            #include <skinning_pars_vertex>
            void main(){
                vec3 transformed=position, objectNormal=normal;
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                #include <morphtarget_vertex>
                #include <skinning_vertex>
                vRest=position;
                vDye=color.rgb;
                vNormal=mat3(modelMatrix)*objectNormal;
                vWorld=(modelMatrix*vec4(transformed,1.)).xyz;
                gl_Position=projectionMatrix*viewMatrix*vec4(vWorld,1.);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vRest, vNormal, vWorld, vDye;
            ${plush}
            void main(){
                vec3 N=normalize(vNormal);
                vec3 V=normalize(cameraPosition-vWorld);
                vec3 color=illuminate(vRest,N,V,pigment(vRest,vDye));
                color*=.84;
                gl_FragColor=vec4(color,1.);
                #include <colorspace_fragment>
            }
        `,
    });
}

export function createStrandMaterial(uniforms, surface) {
    return new THREE.ShaderMaterial({
        side: THREE.DoubleSide,
        uniforms: { ...uniforms, uSurface: { value: surface } },
        vertexShader: /* glsl */ `
            attribute vec3 aRoot, aDye;
            attribute vec4 aWeights, aSample;
            uniform sampler2D uSurface;
            uniform float uTime, uWindStrength, uPetStrength;
            uniform vec3 uWindDir, uInertiaOffset, uPetWorldPos, uPetDir;
            varying vec3 vColor;
            ${plush}
            vec3 fetchVertex(int i){
                int width=textureSize(uSurface,0).x;
                return texelFetch(uSurface,ivec2(i%width,i/width),0).xyz;
            }
            vec3 interpolateSurface(int channel) {
                ivec3 idx=ivec3(aRoot)*3+channel;
                return fetchVertex(idx.x)*(1.-aWeights.x-aWeights.y)+
                       fetchVertex(idx.y)*aWeights.x+fetchVertex(idx.z)*aWeights.y;
            }
            void main() {
                vec3 root=interpolateSurface(0);
                vec3 N=normalize(interpolateSurface(1));
                vec3 V=normalize(cameraPosition-root);
                if (dot(N,V)<-.32) {
                    gl_Position=vec4(2.,2.,2.,1.);
                    vColor=vec3(0.);
                    return;
                }
                vec3 comb=interpolateSurface(2);
                comb=normalize(comb-N*dot(comb,N)+vec3(.0001));
                vec3 bitangent=cross(N,comb);
                float r=aWeights.w, q=aSample.w;
                float h=position.y;
                float len=aWeights.z*(.55+.57*r+.28*pow(r,12.));
                float phase=dot(root,uWindDir)*5.2+root.y*2.4;
                float gust=.51+.32*sin(uTime*2.35-phase)+.17*sin(uTime*4.9-phase*1.65);
                vec3 delta=root-uPetWorldPos;
                float pet=exp(-dot(delta,delta)/.022)*uPetStrength;
                vec3 bend=uWindDir*(gust*uWindStrength)+uInertiaOffset+uPetDir*pet*.023;
                bend-=N*min(0.,dot(N,bend));
                vec3 flow=comb*(.69+.28*q)+bitangent*((q-.5)*.47);
                vec3 lift=N*(.43+.36*r);
                vec3 curve=bend*min(1.,len*31.)+len*(flow*.42-lift*.32);
                vec3 tangent=len*(lift+flow*.68)+curve*(2.*h);
                vec3 center=root+len*(lift+flow*.68)*h+curve*(h*h);
                vec3 side=normalize(cross(V,tangent)+vec3(.000001));
                float width=(.00073+.00061*q)*(1.-h*.70);
                vec3 world=center+side*position.x*width;
                vec3 color=illuminate(aSample.xyz,N,V,pigment(aSample.xyz,aDye));
                // Fibre sheen and transmission are strongest at grazing tips.
                float th=dot(normalize(tangent),normalize(V+uKeyLightDir));
                float sheen=pow(max(0.,1.-th*th),10.);
                float edge=sq(1.-max(0.,dot(N,V)));
                vColor=color*(.665+.453*h+.366*(q-.5)+.143*r);
                vColor+=h*(vec3(.06,.055,.04)*sheen + vec3(.155,.14,.115)*edge);
                gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vColor;
            void main(){
                gl_FragColor=vec4(vColor,1.);
                #include <colorspace_fragment>
            }
        `,
    });
}
