// Small stand-in for Node's "events" module in the browser bundle.
// One dependency of the rendering library (an XML writer the viewer never
// calls) extends EventEmitter when it loads, so the class has to exist.

export class EventEmitter {
  constructor() {
    this._listeners = new Map();
  }

  on(name, listener) {
    const list = this._listeners.get(name) || [];
    list.push(listener);
    this._listeners.set(name, list);
    return this;
  }

  addListener(name, listener) {
    return this.on(name, listener);
  }

  once(name, listener) {
    const wrapped = (...args) => {
      this.off(name, wrapped);
      listener.apply(this, args);
    };
    return this.on(name, wrapped);
  }

  off(name, listener) {
    const list = this._listeners.get(name) || [];
    this._listeners.set(name, list.filter((item) => item !== listener));
    return this;
  }

  removeListener(name, listener) {
    return this.off(name, listener);
  }

  removeAllListeners(name) {
    if (name === undefined) this._listeners.clear();
    else this._listeners.delete(name);
    return this;
  }

  emit(name, ...args) {
    const list = this._listeners.get(name) || [];
    for (const listener of list.slice()) listener.apply(this, args);
    return list.length > 0;
  }

  listenerCount(name) {
    return (this._listeners.get(name) || []).length;
  }
}

export default EventEmitter;
