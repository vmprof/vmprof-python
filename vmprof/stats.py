from vmprof.reader import AssemblerCode, JittedCode, NativeCode

class EmptyProfileFile(Exception):
    pass

def _count_str(count):
    if count == int(count):
        return '%d' % count
    return '%.1f' % count

class Stats(object):
    """ profiles is a list of (trace, weight, thread_id[, mem_in_kb]).

    The weight is the number of timer periods the sample stands for.  It
    is 1 for files without sample timestamps, and >= 1.0 (a float) when
    the reader could tell that timer signals were lost between samples.
    Every count in the tree, in top_profile() and in function_profile()
    is a sum of weights.
    """
    def __init__(self, profiles, adr_dict=None, jit_frames=None, interp=None,
                 meta=None, start_time=None, end_time=None, state=None):
        self.profiles = profiles
        self.adr_dict = adr_dict
        self.functions = {}
        self.n_samples = len(profiles)
        self.expected_samples = sum(p[1] for p in profiles)
        # kludgy, state is optional. stats should only take state as input
        self.state = state
        if state:
            self.profile_lines = state.profile_lines
            self.profile_memory = state.profile_memory
            self.lost_time = state.lost_time
            self.spans = state.spans
            self.sample_times = state.sample_times
        else:
            # unknown, for tests only
            self.profile_lines = False
            self.profile_memory = False
            self.lost_time = 0.0
            self.spans = {}
            self.sample_times = []
        self.generate_top()
        if jit_frames is None:
            jit_frames = set()
        if interp is None:
            interp = 'pypy' # why not
        self.interp = interp
        self.jit_frames = jit_frames
        self.meta = meta or {}
        self.start_time = start_time
        self.end_time = end_time

    def for_span(self, span_id):
        """ Stats of only the samples taken while the span with this id
        was open, see vmprof.span(). """
        span = self.spans[span_id]
        if span.start is None or span.stop is None:
            raise ValueError("span %d is incomplete" % span_id)
        selected = [(p, t) for p, t in zip(self.profiles, self.sample_times)
                    if span.start <= t <= span.stop]
        stats = Stats([p for p, t in selected], self.adr_dict,
                      self.jit_frames, self.interp, self.meta,
                      self.start_time, self.end_time, self.state)
        stats.sample_times = [t for p, t in selected]
        return stats

    def get_runtime_in_microseconds(self):
        if self.start_time is None or self.end_time is None:
            return 0 # old versions that do not emit start or end time
        ts = self.end_time - self.start_time
        return ts.total_seconds() * 1000000

    def get_lost_fraction(self):
        """ The fraction of timer periods for which no sample was taken,
        as judged from the sample timestamps: 0.0 means every timer signal
        produced a sample, 0.25 means one in four was lost.  Always 0.0 for
        files without timestamps.  Time cut off by the reader's
        max_sample_gap is not included here, see self.lost_time.
        """
        if not self.expected_samples:
            return 0.0
        return 1.0 - float(self.n_samples) / self.expected_samples

    def get_name(self, addr):
        if addr not in self.adr_dict:
            return "unknown"
        line = self.adr_dict[addr]
        return line.split(":")[1]

    def find_addrs_containing_name(self, part):
        for adr, name in self.adr_dict.items():
            n, symbol, _, _ = name.split(':', 3)
            if part in symbol:
                yield adr

    def get_addr_info(self, addr):
        name = self.adr_dict.get(addr, None)
        if not name:
            return None
        lang, symbol, line, file = name.split(':', 3)
        return lang, symbol, line, file

    def getargv(self):
        return self.meta.get('argv', '')

    def getmeta(self, key, default):
        return self.meta.get(key, default) 

    def display(self, no):
        prof = self.profiles[no][0]
        return [self._get_name(elem) for elem in prof]

    def generate_top(self):
        for profile in self.profiles:
            current_iter = {}
            weight = profile[1]
            for i, addr in enumerate(profile[0]):
                if self.profile_lines and i % 2 == 1:
                    # this entry in the profile is a negative number indicating a line
                    assert addr <= 0
                    continue
                if addr not in current_iter:  # count only topmost
                    self.functions[addr] = self.functions.get(addr, 0) + weight
                    current_iter[addr] = None

    def top_profile(self):
        return [(self._get_name(k), v) for (k, v) in self.functions.items()]

    def _get_name(self, addr):
        if self.adr_dict is not None:
            return self.adr_dict.get(addr, '<unknown code>')

        return addr

    def function_profile(self, top_function):
        """ Show functions that we call (directly or indirectly) under
        a given addr
        """
        result = {}
        total = 0
        for profile in self.profiles:
            current_iter = {}  # don't count twice
            counting = False
            weight = profile[1]
            for addr in profile[0]:
                if counting:
                    if addr in current_iter:
                        continue
                    current_iter[addr] = None
                    result[addr] = result.get(addr, 0) + weight
                else:
                    if addr == top_function:
                        counting = True
                        total += weight
        result = sorted(result.items(), key=lambda a: a[1])
        return result, total

    def get_top(self, profiles):
        for prof in profiles:
            if prof[0]:
                break
        else:
            raise EmptyProfileFile()
        top_addr = prof[0][0]
        top = Node(top_addr, self._get_name(top_addr))
        top.count = self.expected_samples
        return top

    def get_tree(self):
        # fine the first non-empty profile

        top = self.get_top(self.profiles)
        addr = None
        for profile in self.profiles:
            last_addr = top.addr
            cur = top
            weight = profile[1]
            for i in range(0, len(profile[0])):
                if isinstance(profile[0][i], AssemblerCode):
                    continue # just ignore it for now
                addr = profile[0][i]

                if addr <= 0:
                    # negative address means line number
                    cur.lines[-addr] = cur.lines.get(-addr, 0) + weight
                else:
                    if addr == last_addr:
                        continue  # ignore duplicates
                    last_addr = addr
                    name = self._get_name(addr)
                    cur = cur.add_child(addr, name, weight)
            if isinstance(addr, JittedCode):
                cur.meta['jit'] = cur.meta.get('jit', 0) + weight
            if isinstance(addr, NativeCode):
                cur.meta['native'] = cur.meta.get('native', 0) + weight
        # get the first "interesting" node, that is after vmprof and pypy
        # mess

        return self.filter_top(top)

    def filter_top(self, top):
        first_top = top

        while True:
            if top.name.startswith('py:<module>') and 'vmprof/__main__.py' not in top.name:
                return top
            if len(top.children) > 1:
                # pick the biggest one in case of branches in vmprof
                next = None
                count = -1
                for c in top.children.values():
                    if c.count > count:
                        count = c.count
                        next = c
                top = next
            else:
                try:
                    top = top['']
                except KeyError:
                    break

        return first_top


class Node(object):
    """ children is a dict of addr -> Node
    """
    _self_count = None
    flat = False

    def __init__(self, addr, name, count=1, children=None):
        if children is None:
            children = {}
        self.children = children
        self.name = name
        self.addr = addr
        self.count = count # starts at 1
        self.jitcodes = {}
        self.meta = {}
        self.lines = {}

    def __getitem__(self, item):
        if isinstance(item, int):
            return self.children[item]
        for v in self.children.values():
            if item in v.name:
                return v
        raise KeyError

    def as_json(self):
        import json
        return json.dumps(self._serialize())

    def _serialize(self):
        chld = [ch._serialize() for ch in self.children.values()]
        # if we don't make str() of addr here, JS does its
        # int -> float -> int losy convertion without
        # any warning
        return [self.name, str(self.addr), self.count, self.meta, chld]

    def _rec_count(self):
        c = 1
        for x in self.children.values():
            c += x._rec_count()
        return c

    def walk(self, callback):
        callback(self)
        for c in self.children.values():
            c.walk(callback)

    def cumulative_meta(self, d=None):
        if d is None:
            d = {}
        for c in self.children.values():
            c.cumulative_meta(d)
        for k, v in self.meta.items():
            d[k] = d.get(k, 0) + v
        return d

    def _filter(self, count):
        # XXX make a copy
        for key, c in self.children.items():
            if c.count < count:
                del self.children[key]
            else:
                c._filter(count)

    def get_self_count(self):
        if self._self_count is not None:
            return self._self_count
        self._self_count = self.count
        for elem in self.children.values():
            self._self_count -= elem.count
        return self._self_count

    self_count = property(get_self_count)

    def add_child(self, addr, name, count=1):
        try:
            next = self.children[addr]
            next.count += count
        except KeyError:
            next = Node(addr, name, count)
            self.children[addr] = next
        return next

    def __eq__(self, other):
        if not isinstance(other, Node):
            return False
        return self.name == other.name and self.addr == other.addr and self.count == other.count and self.children == other.children

    def __ne__(self, other):
        return not self == other

    def __repr__(self):
        items = sorted(self.children.items())
        child_str = ", ".join([("(%s, %s)" % (_count_str(v.count), v.name))
                               for k, v in items])
        return '<Node: %s (%s) [%s]>' % (self.name, _count_str(self.count),
                                         child_str)
