"""Conservative streaming speech filtering and bilingual sentence boundaries."""

import re


class StreamingSpeechFilter:
    def __init__(self):
        self.stack = []
        self.star = False
        self.started = False
        self.blocked = False
        self.marker = None

    def feed(self, text, final=False):
        """Filter chunks, or omit complete code spans from a full final text."""
        text = str(text or '')
        output = []
        pairs = {'[': ']', '(': ')', '\uff08': '\uff09', '\u3010': '\u3011', '{': '}'}
        index = 0
        while index < len(text):
            if self.blocked:
                break
            char = text[index]
            index += 1
            if self.stack:
                # Retain only the short debug/MTrigger prefix, not action content.
                if self.marker is not None and len(self.marker) < 9 and char != self.stack[-1]:
                    self.marker += char
                if char in pairs:
                    self.stack.append(pairs[char])
                elif char == self.stack[-1]:
                    self.stack.pop()
                    if not self.stack:
                        marker, self.marker = (self.marker or '').lower(), None
                        if marker == 'debug' or marker.startswith('mtrigger'):
                            self.blocked = True
                            break
                continue
            if char == '*':
                self.star = not self.star
                if self.star:
                    output.append(' ')
                continue
            if self.star:
                continue
            # Code / JSON are deferred in a stream; annotations stay opaque.
            if not self.started and char == '{':
                self.blocked = True
                break
            if char == '`':
                if not final:
                    self.blocked = True
                    break
                start = index - 1
                while index < len(text) and text[index] == '`':
                    index += 1
                delimiter = text[start:index]
                closing = text.find(delimiter, index)
                while closing >= 0:
                    end = closing + len(delimiter)
                    if text[closing - 1] != '`' and text[end:end + 1] != '`':
                        break
                    closing = text.find(delimiter, end)
                if closing < 0:
                    self.blocked = True
                    break
                index = end
                output.append(' ')
                continue
            if char in pairs:
                self.marker = '' if char == '[' else None
                self.stack.append(pairs[char])
                output.append(' ')
                continue
            if not char.isspace():
                self.started = True
            output.append(char)
        return ''.join(output)


class SentenceSegmenter:
    ABBREVIATIONS = frozenset({'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr', 'st', 'vs', 'etc', 'e.g', 'i.e', 'u.s', 'u.k'})

    def __init__(self):
        self.buffer = ''

    def feed(self, text, final=False):
        self.buffer += str(text or '')
        ready = []
        start = index = 0
        punctuation = '.?!\u3002\uff01\uff1f\u2026\n'
        while index < len(self.buffer):
            char = self.buffer[index]
            if char not in punctuation:
                index += 1
                continue
            end = index + 1
            while end < len(self.buffer) and self.buffer[end] in punctuation:
                end += 1
            if end == len(self.buffer) and not final:
                break  # Wait for lookahead, including the next chunk's digits.
            if char == '.' and end == index + 1:
                previous = self.buffer[index - 1] if index else ''
                following = self.buffer[end:end + 1]
                word = re.search(r'([A-Za-z][A-Za-z.]*)$', self.buffer[start:index])
                abbreviation = bool(word and (word[1].lower() in self.ABBREVIATIONS or len(word[1]) == 1))
                if (previous.isdigit() and following.isdigit()) or abbreviation or (following and not following.isspace()):
                    index = end
                    continue
            segment = self.buffer[start:end].strip()
            if segment:
                ready.append(segment)
            start = index = end
        self.buffer = self.buffer[start:]
        if final:
            if self.buffer.strip():
                ready.append(self.buffer.strip())
            self.buffer = ''
        return ready
