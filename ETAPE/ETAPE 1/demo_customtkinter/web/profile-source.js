"use strict";
window.trafficProfileSource = (() => {
  function sourceKey(value){
    const name=String(value||"").split(/[\\/]/).pop().toLocaleLowerCase();
    if(name==="caméra usb (direct)"||name==="camera.mjpg")return "camera.mjpg";
    return name.replace(/\.[^.]+$/g,"");
  }
  function profileMatchesSource(profileSource,source){return Boolean(profileSource&&sourceKey(profileSource)===sourceKey(source))}
  return {profileMatchesSource};
})();
