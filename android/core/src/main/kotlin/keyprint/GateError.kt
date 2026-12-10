package keyprint

/** The only exception [Kpf.open] throws: every malformed or unauthorised input maps here. */
class GateError(val gate: String, msg: String) : Exception("[$gate] $msg")
