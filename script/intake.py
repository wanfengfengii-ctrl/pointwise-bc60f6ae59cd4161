from dataclasses import dataclass


LANGUAGES = ('zh', 'es')
SCREEN_LANGUAGES = ('zh', 'es', 'both')


class InvalidRelease(ValueError):
    pass


@dataclass(frozen=True)
class SourceSegment:
    language: str
    segment_id: str
    text: str
    start: int
    end: int


def parse_release_input(payload):
    if not isinstance(payload, dict) or set(payload) != {'segments'}:
        raise InvalidRelease('provide a segments array')
    rows = payload['segments']
    if not isinstance(rows, list):
        raise InvalidRelease('segments must be an array')
    segments = []
    fields = {'language', 'segment_id', 'text', 'start', 'end'}
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != fields:
            raise InvalidRelease(f'segment {index} has invalid fields')
        if row['language'] not in LANGUAGES:
            raise InvalidRelease(f'segment {index} has an unsupported language')
        for field in ('segment_id', 'text'):
            if not isinstance(row[field], str) or not row[field].strip():
                raise InvalidRelease(f'segment {index} requires nonempty {field}')
        if type(row['start']) is not int or type(row['end']) is not int:
            raise InvalidRelease(f'segment {index} requires integer endpoints')
        segments.append(SourceSegment(**row))
    if {segment.language for segment in segments} != set(LANGUAGES):
        raise InvalidRelease('both zh and es scripts are required')
    return tuple(segments)
