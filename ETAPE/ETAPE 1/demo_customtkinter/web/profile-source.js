"use strict";
window.trafficProfileSource = (() => {
  function sourceKey(value){return String(value||"").split(/[\\/]/).pop().replace(/\.[^.]+$/g,"").toLocaleLowerCase()}
  function profileMatchesSource(profileSource,source){return Boolean(profileSource&&sourceKey(profileSource)===sourceKey(source))}
  return {profileMatchesSource};
})();
