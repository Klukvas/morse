// Compare isolated local builds. No cookies or storage are imported from a user profile.
const fs = require('node:fs');
const path = require('node:path');
const [before, after, directory, theme = 'light'] = process.argv.slice(2);
const loopback = value => {
  const u = new URL(value);
  return ['http:', 'https:'].includes(u.protocol) && ['localhost','127.0.0.1','[::1]'].includes(u.hostname)
    && !u.username && !u.password;
};
async function run() {
  if (!directory || !loopback(after) || (before !== 'new' && !loopback(before))) {
    throw Error('Usage: node capture.cjs BEFORE_URL|new AFTER_URL OUTPUT_DIR [light|dark]. Local previews only.');
  }
  const local = path.join(require('node:os').homedir(),'.local','share','morse','node_modules','playwright');
  const {chromium} = require(process.env.MORSE_PLAYWRIGHT ||
    (fs.existsSync(local) ? local : require.resolve('playwright', {paths:[process.cwd()]})));
  const options = { headless:true };
  if (!fs.existsSync(chromium.executablePath()) && fs.existsSync('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')) {
    options.channel = 'chrome';
  }
  // The server runs outside the sandbox; launch options (channel) reach it as a header, and it rejects unsafe ones.
  const browser = process.env.MORSE_PW_WS
    ? await chromium.connect(process.env.MORSE_PW_WS, {headers:{'x-playwright-launch-options':JSON.stringify(options)}})
    : await chromium.launch(options);
  try {
    fs.mkdirSync(directory, {recursive:true, mode:0o700});
    for (const [label,width,height] of [['desktop',1440,900],['mobile',390,844]]) {
      const pair = {};
      for (const [stage,url] of [['before',before],['after',after]]) {
        if (url === 'new') continue;
        const ctx = await browser.newContext({viewport:{width,height},colorScheme:theme,deviceScaleFactor:1,serviceWorkers:'block'});
        await ctx.route('**/*', route => loopback(route.request().url()) ? route.continue() : route.abort());
        const page = await ctx.newPage();
        const response = await page.goto(url,{waitUntil:'load', timeout:30000});
        if (!response?.ok() || !loopback(page.url())) throw Error('Local build unavailable');
        const overflow = await page.evaluate(async () => {
          await document.fonts.ready;
          for(let i=0; i<40 && i*innerHeight<document.documentElement.scrollHeight; i++) {
            scrollTo(0,i*innerHeight);
            await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
          }
          scrollTo(0,0);
          return Math.max(0,document.documentElement.scrollWidth-innerWidth);
        });
        const png = await page.screenshot({fullPage:true, animations:'disabled', caret:'hide',scale:'css'});
        fs.writeFileSync(path.join(directory,stage+'-'+label+'.png'),png,{mode:0o600,flag:'wx'});
        pair[stage]=png.toString('base64');
        console.log(stage,label,'horizontal overflow:',overflow);
        await ctx.close();
      }
      if (!pair.before) continue;
      const blank = await browser.newPage();
      const stats = await blank.evaluate(async pair => {
        const load=async content=>{
          const img=new Image();
          img.src='data:image/png;base64,'+content;
          await img.decode();
          return img;
        };
        const a=await load(pair.before), b=await load(pair.after);
        const canvas=document.createElement('canvas');
        canvas.width=Math.max(a.width,b.width); canvas.height=Math.max(a.height,b.height);
        const ctx=canvas.getContext('2d',{willReadFrequently:true});
        const data=image=>{
          ctx.clearRect(0,0,canvas.width,canvas.height);
          ctx.drawImage(image,0,0);
          return new Uint32Array(ctx.getImageData(0,0,canvas.width,canvas.height).data.buffer);
        };
        const x=data(a),y=data(b);
        let changed=0;
        for(let i=0;i<x.length;i++) if(x[i]!==y[i]) changed++;
        return {changedPixels:changed, totalPixels:x.length, heightDelta:b.height-a.height};
      },pair);
      console.log(label,stats);
      await blank.close();
    }
  } finally { await browser.close(); }
}
run().catch(e=>{console.error(e.message);process.exitCode=1;});
