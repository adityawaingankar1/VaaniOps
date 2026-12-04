// AudioWorklet: convert mono browser samples to 16 kHz signed little-endian PCM.
class Capture extends AudioWorkletProcessor {
  constructor(){super();this.sum=0;this.count=0;this.phase=0;this.buf=new Int16Array(1280);this.i=0;}
  process(inputs){
    const a=inputs[0]?.[0]; if(!a)return true;
    for(const x of a){
      this.sum+=x;this.count++;this.phase+=16000;
      if(this.phase>=sampleRate){
        this.phase-=sampleRate;
        let s=Math.max(-1,Math.min(1,this.sum/this.count));
        this.sum=0;this.count=0;
        this.buf[this.i++]=s<0?s*32768:s*32767;
        if(this.i===1280){this.port.postMessage(this.buf.buffer,[this.buf.buffer]);this.buf=new Int16Array(1280);this.i=0;}
      }
    }
    return true;
  }
}
registerProcessor('vaani-capture',Capture);
