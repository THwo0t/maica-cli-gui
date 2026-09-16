"""Conservative streaming speech filtering and bilingual sentence boundaries."""

import re


class StreamingSpeechFilter:
    def __init__(self):
        self.stack = []
        self.star = False
        self.started = False
        self.blocked = False

    def feed(self, text):
        output = []
        pairs = {'[': ']', '(': ')', '\uff08': '\uff09', '\u3010': '\u3011'}
        for char in str(text or ''):
            if self.blocked:
                break
            # Code / JSON are ambiguous until final parsing. Never speak fields.
            if char == '`' or (not self.started and char == '{'):
                self.blocked = True
                break
            if self.stack:
                if char in pairs:
                    self.stack.append(pairs[char])
                elif char == self.stack[-1]:
                    self.stack.pop()
                continue
            if char == '*':
                self.star = not self.star
                continue
            if self.star:
                continue
            if char in pairs:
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
