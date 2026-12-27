#!/bin/bash
# slow_line.sh MBIT BUFFER_PACKETS: a computer of its own behind a slow line, 40 ms away from everything
set -e
sudo modprobe sch_netem || { sudo apt-get install -y -q "linux-modules-extra-$(uname -r)" > /dev/null; sudo modprobe sch_netem; }
out=$(ip route show default | awk '{print $5; exit}')
sudo ip netns add slow
sudo ip link add near type veth peer name far
sudo ip link set far netns slow
sudo ip addr add 10.9.0.1/24 dev near; sudo ip link set near up
sudo ip netns exec slow ip addr add 10.9.0.2/24 dev far
sudo ip netns exec slow ip link set far up; sudo ip netns exec slow ip link set lo up
sudo ip netns exec slow ip route add default via 10.9.0.1
sudo sysctl -qw net.ipv4.ip_forward=1
sudo iptables -t nat -A POSTROUTING -s 10.9.0.0/24 -o "$out" -j MASQUERADE
sudo iptables -I FORWARD -j ACCEPT
sudo ethtool -K near tso off gso off gro off > /dev/null || true
sudo ethtool -K "$out" gro off lro off > /dev/null || true
sudo mkdir -p /etc/netns/slow; echo "nameserver 1.1.1.1" | sudo tee /etc/netns/slow/resolv.conf > /dev/null
sudo tc qdisc add dev near root netem delay 40ms rate "$1mbit" limit "$2"
py=$(which python)
for v in none now window:262144 window:131072 window:65536 share:0.7 now none; do
  sudo ip netns exec slow "$py" experiment/line.py "$v" 32
done
echo "a plain curl, as any other program would:"
(sudo ip netns exec slow curl -sL -m 32 -o /dev/null "$("$py" -c "import sys; sys.path.insert(0,'src'); from yeddin.infrastructure.model_store import PARAKEET; print(PARAKEET[3].url)")" || true) &
sudo ip netns exec slow "$py" experiment/line.py none 30
wait
