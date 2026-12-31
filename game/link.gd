class_name Link
extends RefCounted
## The connection to the Python battle server: one JSON object per line.
## See openfield/rendering/live_server.py for the messages.

var _socket := StreamPeerTCP.new()
var _unread := PackedByteArray()


func open(port: int) -> void:
	_socket.connect_to_host("127.0.0.1", port)


func is_lost() -> bool:
	var status := _socket.get_status()
	return status == StreamPeerTCP.STATUS_ERROR or status == StreamPeerTCP.STATUS_NONE


func send(message: Dictionary) -> void:
	if _socket.get_status() == StreamPeerTCP.STATUS_CONNECTED:
		_socket.put_data((JSON.stringify(message) + "\n").to_utf8_buffer())


func receive() -> Array[Dictionary]:
	var messages: Array[Dictionary] = []
	_socket.poll()
	if _socket.get_status() != StreamPeerTCP.STATUS_CONNECTED:
		return messages
	var waiting := _socket.get_available_bytes()
	if waiting > 0:
		_unread.append_array(_socket.get_data(waiting)[1])
	var end := _unread.find(10)
	while end >= 0:
		messages.append(JSON.parse_string(_unread.slice(0, end).get_string_from_utf8()))
		_unread = _unread.slice(end + 1)
		end = _unread.find(10)
	return messages
