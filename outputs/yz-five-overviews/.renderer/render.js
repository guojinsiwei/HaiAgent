import {exportToSvg, convertToExcalidrawElements} from '@excalidraw/excalidraw';
import mxFactory from 'mxgraph';
window.EXCALIDRAW_ASSET_PATH='./node_modules/@excalidraw/excalidraw/dist/prod/';
window.renderExcalidraw=async(data)=>{
 data.elements=convertToExcalidrawElements(data.elements).map(e=>({...e,roughness:0,fontFamily:e.type==='text'?3:e.fontFamily}));
 const svg=await exportToSvg({elements:data.elements,appState:{...data.appState,exportBackground:true,exportWithDarkMode:false},files:{}});
 document.body.replaceChildren(svg);window.nativeData=data;return svg.outerHTML;
};
window.renderDrawio=(xml)=>{
 const mx=mxFactory({mxBasePath:'./node_modules/mxgraph/javascript/src',mxLoadResources:false,mxLoadStylesheets:false});
 Object.assign(window,mx);
 const holder=document.createElement('div');document.body.appendChild(holder);
 const graph=new mx.mxGraph(holder);graph.setHtmlLabels(false);
 const doc=mx.mxUtils.parseXml(xml);new mx.mxCodec(doc).decode(doc.getElementsByTagName('mxGraphModel')[0],graph.getModel());
 graph.view.validate();
 const root=mx.mxUtils.createXmlDocument();const svg=root.createElementNS(mx.mxConstants.NS_SVG,'svg');
 const model=doc.getElementsByTagName('mxGraphModel')[0];const W=model.getAttribute('pageWidth')||'1600',H=model.getAttribute('pageHeight')||'960';
 svg.setAttribute('xmlns',mx.mxConstants.NS_SVG);svg.setAttribute('width',W);svg.setAttribute('height',H);svg.setAttribute('viewBox',`0 0 ${W} ${H}`);
 root.appendChild(svg);const bg=root.createElementNS(mx.mxConstants.NS_SVG,'rect');bg.setAttribute('width',W);bg.setAttribute('height',H);bg.setAttribute('fill','white');svg.appendChild(bg);
 const canvas=new mx.mxSvgCanvas2D(svg);const exporter=new mx.mxImageExport();
 graph.getChildCells(graph.getDefaultParent()).forEach(cell=>exporter.drawState(graph.view.getState(cell),canvas));
 const result=new XMLSerializer().serializeToString(svg);document.body.innerHTML=result;return result;
};
window.rendererReady=true;
