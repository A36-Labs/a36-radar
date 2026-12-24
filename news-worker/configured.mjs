import publishers from "../sources.json" with {type:"json"};
import worker from "./worker.mjs";

export default {
  fetch(request, env) {
    return worker.fetch(request, {...env, PUBLISHERS:publishers});
  },
};
