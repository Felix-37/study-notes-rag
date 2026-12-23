# Computer networks: transport layer

TCP and UDP both use ports to deliver data to the right application. UDP adds little more than a checksum: it sends datagrams with no connection, no order and no retransmission. It suits voice calls and DNS queries, where a late packet is worth nothing.

TCP opens a connection with a three-way handshake: SYN, SYN-ACK and ACK. Each side picks a random initial sequence number, which makes it harder for an attacker to inject data into the connection. It closes with FIN from each side, and the side that closes first stays in TIME_WAIT so that delayed segments from the old connection do not reach a new one.

Reliability comes from sequence numbers, acknowledgements and timers. If the acknowledgement does not arrive in time, the segment is sent again. Three duplicate acknowledgements also trigger a retransmission without waiting for the timer, which is called fast retransmit.

Flow control and congestion control are different things. Flow control protects the receiver: it announces in each segment how much buffer space it has left. Congestion control protects the network. The sender keeps a congestion window that doubles every round trip during slow start and, after the threshold, grows by one segment per round trip. After a timeout the window goes back to one segment.

In the capture we did in the lab, the server at port 8443 had a round trip time of 42 ms, and the loss rate was 0.7 percent. The professor recommends the display filter tcp.analysis.retransmission to find retransmitted segments.

The midterm covers up to congestion control. TLS and QUIC are out.
