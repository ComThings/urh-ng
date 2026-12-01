"""
Build the body of a Kaiju analyze/detailed request from URH messages.
"""

from urh.signalprocessing.Message import Message

FORMAT_BITS = "bits"
FORMAT_HEX = "hex"
FORMAT_DURATIONS = "durations"
FORMATS = (FORMAT_BITS, FORMAT_HEX, FORMAT_DURATIONS)

# Kaiju modulation codes, URH ASK is On-Off Keying for the remotes Kaiju decodes
MODULATION_CODES = {"ASK": 48, "FSK": 0, "GFSK": 16}

# Tells Kaiju which client sent the analysis request
REQUEST_ORIGIN = "API URH-NG"

# Ranges accepted by Kaiju, values out of range are not sent
FREQUENCY_RANGE = (100_000_000, 950_000_000)
SAMPLING_RATE_RANGE = (100, 25_000_000)

# Kaiju turns a newline in a bit or hex stream into a separator between codewords
MESSAGE_SEPARATOR = "\n"


def slice_message(message, start: int, end: int, keep_pause: bool):
    """
    Copy a part of a message, to send only the bits selected by the user.

    :param message: demodulated message
    :type message: Message
    :param start: first bit of the part
    :param end: end of the part, excluded
    :param keep_pause: keep the pause after the message, for a part reaching the end of the message
    :return: the part, with its bit sample positions so pulse durations stay exact
    :rtype: Message
    """
    num_bits = len(message.plain_bits)
    positions = list(message.bit_sample_pos)
    bit_sample_pos = positions[start : end + 1] if len(positions) == num_bits + 1 else None
    return Message(
        message.plain_bits[start:end],
        message.pause if keep_pause and end == num_bits else 0,
        message.message_type,
        decoder=message.decoder,
        bit_sample_pos=bit_sample_pos,
        samples_per_symbol=message.samples_per_symbol,
        bits_per_symbol=message.bits_per_symbol,
    )


def bit_stream(messages: list, decoded: bool) -> str:
    """
    Concatenate the bits of messages, one message per line.

    :param messages: messages to send
    :type messages: list of Message
    :param decoded: use the decoded bits instead of the demodulated ones
    :return: the rawBitStream value
    """
    return MESSAGE_SEPARATOR.join(
        msg.decoded_bits_str if decoded else msg.plain_bits_str for msg in messages
    )


def hex_stream(messages: list, decoded: bool) -> str:
    """
    Concatenate the hex representation of messages, one message per line.

    :param messages: messages to send
    :type messages: list of Message
    :param decoded: use the decoded bits instead of the demodulated ones
    :return: the rawHexStream value
    """
    return MESSAGE_SEPARATOR.join(
        msg.decoded_hex_str if decoded else msg.plain_hex_str for msg in messages
    )


def message_durations(message, sample_rate: float) -> list:
    """
    Convert a demodulated message to signed pulse durations: positive for a high level, negative for a low one.
    The pause after the message is appended as a low level.

    :param message: demodulated message
    :type message: Message
    :param sample_rate: sample rate of the signal of the message, in Hz
    :return: durations in microseconds
    :rtype: list of int
    """
    bits = message.plain_bits
    if len(bits) == 0:
        return []

    # bit_sample_pos holds the first sample of each bit, then the start of the pause
    positions = list(message.bit_sample_pos)
    if len(positions) != len(bits) + 1:
        spb = message.samples_per_symbol
        positions = [i * spb for i in range(len(bits) + 1)]

    samples = []
    run_start = 0
    for i in range(1, len(bits) + 1):
        if i == len(bits) or bits[i] != bits[run_start]:
            length = positions[i] - positions[run_start]
            samples.append(length if bits[run_start] else -length)
            run_start = i

    if message.pause > 0:
        samples.append(-message.pause)

    return [int(round(s * 1e6 / sample_rate)) for s in samples]


def duration_stream(messages: list, sample_rates: list) -> str:
    """
    Concatenate the pulse durations of messages, merging consecutive levels of the same sign.

    :param messages: messages to send
    :type messages: list of Message
    :param sample_rates: sample rate of the signal of each message, in Hz
    :type sample_rates: list of float
    :return: the rawDurationStream value, in microseconds
    """
    durations = []
    for msg, sample_rate in zip(messages, sample_rates):
        for d in message_durations(msg, sample_rate):
            if d == 0:
                continue
            if durations and (durations[-1] > 0) == (d > 0):
                durations[-1] += d
            else:
                durations.append(d)

    return " ".join(map(str, durations))


def symbol_rate(message, sample_rate: float) -> int:
    """
    Return the rate of the symbols of a message, which is the samplingRate Kaiju expects for bit and hex streams.

    :param message: demodulated message
    :type message: Message
    :param sample_rate: sample rate of the signal of the message, in Hz
    :return: symbols per second, 0 if unknown or out of the range accepted by Kaiju
    """
    if not sample_rate or not message.samples_per_symbol:
        return 0

    rate = int(round(sample_rate / message.samples_per_symbol))
    return rate if SAMPLING_RATE_RANGE[0] <= rate <= SAMPLING_RATE_RANGE[1] else 0


def build_request_body(
    messages: list,
    signals: list,
    data_format: str,
    decoded: bool,
    include_rf_parameters: bool,
    frequency: float = 0,
) -> dict:
    """
    Build the body of an analyze/detailed request.

    :param messages: messages to send, in order
    :type messages: list of Message
    :param signals: signal of each message, None if the message has no signal
    :type signals: list of Signal
    :param data_format: one of FORMATS
    :param decoded: send the decoded bits instead of the demodulated ones (bits and hex formats only)
    :param include_rf_parameters: add frequency, samplingRate and modulation when they are known
    :param frequency: capture frequency in Hz, 0 if unknown
    :return: the request body, with origin set to REQUEST_ORIGIN
    :raise ValueError: if the messages cannot be sent in the requested format
    """
    if not messages:
        raise ValueError("No message selected.")

    sample_rates = [sig.sample_rate if sig is not None else 0 for sig in signals]

    if data_format == FORMAT_DURATIONS:
        if not all(sample_rates):
            raise ValueError(
                "Durations need the sample rate of the signal. "
                "Send these messages as bits or hex instead."
            )
        body = {"rawDurationStream": duration_stream(messages, sample_rates)}
    elif data_format == FORMAT_HEX:
        body = {"rawHexStream": hex_stream(messages, decoded)}
    elif data_format == FORMAT_BITS:
        body = {"rawBitStream": bit_stream(messages, decoded)}
    else:
        raise ValueError("Unknown data format: {}".format(data_format))

    body["origin"] = REQUEST_ORIGIN

    if include_rf_parameters:
        if FREQUENCY_RANGE[0] <= frequency <= FREQUENCY_RANGE[1]:
            body["frequency"] = int(frequency)

        # Kaiju ignores samplingRate for durations
        rate = symbol_rate(messages[0], sample_rates[0])
        if data_format != FORMAT_DURATIONS and rate and not decoded:
            body["samplingRate"] = rate

        signal = signals[0]
        if signal is not None and signal.modulation_type in MODULATION_CODES:
            body["modulation"] = MODULATION_CODES[signal.modulation_type]

    return body
