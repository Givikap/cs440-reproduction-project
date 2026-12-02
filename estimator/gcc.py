"""
PyInfer GCC Implementation

Credit: A Hybrid Receiver-side Congestion Control Scheme for Web
Real-time Communication,
B. Wang, Y. Zhang, S. Qian, Z. Pan, Y. Xie,
https://dl.acm.org/doi/pdf/10.1145/3458305.3479970,
https://github.com/thegreatwb/HRCC
"""

import collections

kMinNumDeltas = 60
threshold_gain_ = 4
kBurstIntervalMs = 5
kTrendlineWindowSize = 20
kTrendlineSmoothingCoeff = 0.9
kOverUsingTimeThreshold = 10
kMaxAdaptOffsetMs = 15.0
eta = 1.15
alpha = 0.85
k_up_ = 0.0087
k_down_ = 0.039
Time_Interval = 200

kMinBitrateBps = 150_000
kMaxBitrateBps = 20_000_000
kInitialBitrateBps = 2_000_000
kSendTimeWrapMs = 64000
kSeqNumMod = 65536


class GCCEstimator:
    def __init__(self):
        self.reset()

    def reset(self):
        self.packets_list = []
        self.packet_group = []
        self.prev_group = None
        self.first_group_complete_time = -1

        self.acc_delay = 0.0
        self.smoothed_delay = 0.0
        self.acc_delay_list = collections.deque([])
        self.smoothed_delay_list = collections.deque([])

        self.state = "Hold"
        self.last_bandwidth_estimation = kInitialBitrateBps
        self.avg_max_bitrate_kbps_ = -1.0
        self.var_max_bitrate_kbps_ = 0.4
        self.rate_control_region_ = "kRcMaxUnknown"
        self.time_last_bitrate_change_ = -1

        self.gamma1 = 12.5
        self.num_of_deltas_ = 0
        self.time_over_using = -1
        self.prev_trend = 0.0
        self.overuse_counter = 0
        self.overuse_flag = "NORMAL"
        self.last_update_ms = -1
        self.last_update_threshold_ms = -1
        self.now_ms = -1

        self._last_unwrapped_send_time_ms = None
        self._ssrc_unwrapped_seq = {}
        self._ssrc_prev_interval_max_seq = {}

    def _unwrap_send_time_ms(self, raw_send_time_ms: int) -> int:
        raw_send = int(raw_send_time_ms) % kSendTimeWrapMs
        if self._last_unwrapped_send_time_ms is None:
            self._last_unwrapped_send_time_ms = raw_send
            return raw_send
        last_mod = self._last_unwrapped_send_time_ms % kSendTimeWrapMs
        delta = raw_send - last_mod
        if delta < -(kSendTimeWrapMs // 2):
            delta += kSendTimeWrapMs
        elif delta >= (kSendTimeWrapMs // 2):
            delta -= kSendTimeWrapMs
        unwrapped = self._last_unwrapped_send_time_ms + delta
        self._last_unwrapped_send_time_ms = unwrapped
        return unwrapped

    def _unwrap_sequence_number(self, ssrc: int, raw_seq: int) -> int:
        seq = int(raw_seq) % kSeqNumMod
        if ssrc not in self._ssrc_unwrapped_seq:
            self._ssrc_unwrapped_seq[ssrc] = seq
            return seq
        last_seq = self._ssrc_unwrapped_seq[ssrc]
        diff = (seq - (last_seq % kSeqNumMod)) % kSeqNumMod
        if diff >= (kSeqNumMod // 2):
            diff -= kSeqNumMod
        unwrapped = last_seq + diff
        self._ssrc_unwrapped_seq[ssrc] = unwrapped
        return unwrapped

    def report_states(self, stats: dict):
        """
        Store packet header information received within the feedback interval.
        """
        pkt = stats
        ssrc = int(pkt["ssrc"])
        packet_info = PacketInfo()
        packet_info.payload_type = int(pkt["payload_type"])
        packet_info.ssrc = ssrc
        packet_info.sequence_number = self._unwrap_sequence_number(
            ssrc, pkt["sequence_number"]
        )
        packet_info.send_timestamp = self._unwrap_send_time_ms(pkt["send_time_ms"])
        packet_info.receive_timestamp = int(pkt["arrival_time_ms"])
        packet_info.padding_length = int(pkt["padding_length"])
        packet_info.header_length = int(pkt["header_length"])
        packet_info.payload_size = int(pkt["payload_size"])
        packet_info.size = (
            packet_info.header_length
            + packet_info.payload_size
            + packet_info.padding_length
        )
        packet_info.bandwidth_prediction = self.last_bandwidth_estimation
        self.now_ms = packet_info.receive_timestamp

        self.packets_list.append(packet_info)

    def get_estimated_bandwidth(self) -> int:
        """
        Calculate estimated bandwidth in bps.
        """
        BWE_by_delay = self.get_estimated_bandwidth_by_delay()
        BWE_by_loss = self.get_estimated_bandwidth_by_loss()
        bandwidth_estimation = min(BWE_by_delay, BWE_by_loss)
        bandwidth_estimation = int(
            max(kMinBitrateBps, min(kMaxBitrateBps, round(bandwidth_estimation)))
        )
        self.packets_list = []
        self.last_bandwidth_estimation = bandwidth_estimation
        return bandwidth_estimation

    def get_inner_estimation(self):
        BWE_by_delay = self.get_estimated_bandwidth_by_delay()
        BWE_by_loss = self.get_estimated_bandwidth_by_loss()
        self.packets_list = []
        return BWE_by_delay, BWE_by_loss

    def change_bandwidth_estimation(self, bandwidth_prediction):
        self.last_bandwidth_estimation = int(
            max(kMinBitrateBps, min(kMaxBitrateBps, round(bandwidth_prediction)))
        )

    def get_estimated_bandwidth_by_delay(self):
        """
        Bandwidth estimation based on delay.
        """
        if len(self.packets_list) == 0:
            return self.last_bandwidth_estimation

        # 1. Divide packets into burst groups
        pkt_group_list = self.divide_packet_group()
        if not pkt_group_list:
            return self.last_bandwidth_estimation

        # 2. Calculate packet group time deltas (bridging across intervals)
        send_time_delta_list, _, _, delay_gradient_list, groups = (
            self.compute_deltas_for_pkt_group(pkt_group_list)
        )
        if not delay_gradient_list:
            return self.last_bandwidth_estimation

        # 3. Calculate the trendline
        trendline = self.trendline_filter(delay_gradient_list, groups)
        if trendline is None:
            return self.last_bandwidth_estimation

        # 4. Determine the current network status
        self.overuse_detector(trendline, sum(send_time_delta_list))

        # 5. Determine direction for bandwidth adjustment
        state = self.ChangeState()

        # 6. Adjust estimated bandwidth
        return self.rate_adaptation_by_delay(state)

    def get_estimated_bandwidth_by_loss(self):
        """
        Bandwidth estimation based on packet loss.
        """
        loss_rate = self.calculate_loss_rate()
        if loss_rate == -1:
            return self.last_bandwidth_estimation

        return self.rate_adaptation_by_loss(loss_rate)

    def calculate_loss_rate(self):
        """
        Calculate the packet loss rate across all media SSRCs in this interval.
        """
        if len(self.packets_list) == 0:
            return -1

        seqs_by_ssrc = collections.defaultdict(list)
        for pkt in self.packets_list:
            seqs_by_ssrc[pkt.ssrc].append(pkt.sequence_number)

        total_expected = 0
        total_received = 0
        for ssrc, seqs in seqs_by_ssrc.items():
            min_seq = min(seqs)
            max_seq = max(seqs)
            if ssrc in self._ssrc_prev_interval_max_seq:
                prev_max = self._ssrc_prev_interval_max_seq[ssrc]
                if max_seq > prev_max:
                    expected = max_seq - prev_max
                    received = sum(1 for s in seqs if s > prev_max)
                    total_expected += expected
                    total_received += received
                    self._ssrc_prev_interval_max_seq[ssrc] = max_seq
            else:
                if max_seq > min_seq:
                    expected = max_seq - min_seq + 1
                    total_expected += expected
                    total_received += len(seqs)
                self._ssrc_prev_interval_max_seq[ssrc] = max_seq

        if total_expected <= 0:
            return -1

        receive_rate = total_received / total_expected
        return max(0.0, min(1.0, 1.0 - receive_rate))

    def rate_adaptation_by_loss(self, loss_rate):
        """
        Calculate bandwidth estimation based on packet loss rate.
        """
        bandwidth_estimation = self.last_bandwidth_estimation
        if loss_rate > 0.1:
            bandwidth_estimation = self.last_bandwidth_estimation * (
                1 - 0.5 * loss_rate
            )
        elif loss_rate < 0.02:
            bandwidth_estimation = 1.05 * self.last_bandwidth_estimation
        return bandwidth_estimation

    def divide_packet_group(self):
        """
        Divide packets into burst groups based on kBurstIntervalMs.
        """
        if not self.packets_list:
            return []

        pkt_group_list = []
        first_send_time_in_group = self.packets_list[0].send_timestamp
        pkt_group = [self.packets_list[0]]

        for pkt in self.packets_list[1:]:
            if pkt.send_timestamp - first_send_time_in_group <= kBurstIntervalMs:
                pkt_group.append(pkt)
            else:
                group = PacketGroup(pkt_group)
                pkt_group_list.append(group)
                if self.first_group_complete_time == -1:
                    self.first_group_complete_time = group.complete_time
                first_send_time_in_group = pkt.send_timestamp
                pkt_group = [pkt]

        group = PacketGroup(pkt_group)
        pkt_group_list.append(group)
        if self.first_group_complete_time == -1:
            self.first_group_complete_time = group.complete_time

        return pkt_group_list

    def compute_deltas_for_pkt_group(self, pkt_group_list):
        """
        Calculate inter-group send/arrival deltas and delay gradients.
        """
        groups = (
            [self.prev_group] + pkt_group_list
            if self.prev_group is not None
            else pkt_group_list
        )
        self.prev_group = pkt_group_list[-1]

        (
            send_time_delta_list,
            arrival_time_delta_list,
            group_size_delta_list,
            delay_gradient_list,
        ) = ([], [], [], [])
        for idx in range(1, len(groups)):
            send_time_delta = (
                groups[idx].send_time_list[-1] - groups[idx - 1].send_time_list[-1]
            )
            arrival_time_delta = (
                groups[idx].arrival_time_list[-1]
                - groups[idx - 1].arrival_time_list[-1]
            )
            group_size_delta = (
                groups[idx].pkt_group_size - groups[idx - 1].pkt_group_size
            )
            delay = arrival_time_delta - send_time_delta
            self.num_of_deltas_ += 1
            send_time_delta_list.append(send_time_delta)
            arrival_time_delta_list.append(arrival_time_delta)
            group_size_delta_list.append(group_size_delta)
            delay_gradient_list.append(delay)

        return (
            send_time_delta_list,
            arrival_time_delta_list,
            group_size_delta_list,
            delay_gradient_list,
            groups,
        )

    def trendline_filter(self, delay_gradient_list, pkt_group_list):
        """
        Calculate the trendline slope from the delay gradient of packet groups.
        """
        for i, delay_gradient in enumerate(delay_gradient_list):
            accumulated_delay = self.acc_delay + delay_gradient
            smoothed_delay = (
                kTrendlineSmoothingCoeff * self.smoothed_delay
                + (1 - kTrendlineSmoothingCoeff) * accumulated_delay
            )

            self.acc_delay = accumulated_delay
            self.smoothed_delay = smoothed_delay

            arrival_time_ms = pkt_group_list[i + 1].complete_time
            self.acc_delay_list.append(arrival_time_ms - self.first_group_complete_time)
            self.smoothed_delay_list.append(smoothed_delay)
            if len(self.acc_delay_list) > kTrendlineWindowSize:
                self.acc_delay_list.popleft()
                self.smoothed_delay_list.popleft()

        if len(self.acc_delay_list) < kTrendlineWindowSize:
            return None

        avg_acc_delay = sum(self.acc_delay_list) / len(self.acc_delay_list)
        avg_smoothed_delay = sum(self.smoothed_delay_list) / len(
            self.smoothed_delay_list
        )

        numerator = 0.0
        denominator = 0.0
        for i in range(kTrendlineWindowSize):
            dx = self.acc_delay_list[i] - avg_acc_delay
            dy = self.smoothed_delay_list[i] - avg_smoothed_delay
            numerator += dx * dy
            denominator += dx * dx

        return numerator / (denominator + 1e-05)

    def overuse_detector(self, trendline, ts_delta):
        """
        Determine the current network congestion state.
        """
        now_ms = self.now_ms
        if self.num_of_deltas_ < 2:
            return

        modified_trend = (
            trendline * min(self.num_of_deltas_, kMinNumDeltas) * threshold_gain_
        )

        if modified_trend > self.gamma1:
            if self.time_over_using == -1:
                self.time_over_using = ts_delta / 2
            else:
                self.time_over_using += ts_delta
            self.overuse_counter += 1
            if (
                self.time_over_using > kOverUsingTimeThreshold
                and self.overuse_counter > 1
                and trendline >= self.prev_trend
            ):
                self.time_over_using = 0
                self.overuse_counter = 0
                self.overuse_flag = "OVERUSE"
            else:
                self.overuse_flag = "NORMAL"
        elif modified_trend < -self.gamma1:
            self.time_over_using = -1
            self.overuse_counter = 0
            self.overuse_flag = "UNDERUSE"
        else:
            self.time_over_using = -1
            self.overuse_counter = 0
            self.overuse_flag = "NORMAL"

        self.prev_trend = trendline
        self.update_threshold(modified_trend, now_ms)

    def update_threshold(self, modified_trend, now_ms):
        """
        Update the adaptive threshold for determining overload.
        """
        if self.last_update_threshold_ms == -1:
            self.last_update_threshold_ms = now_ms
        if abs(modified_trend) > self.gamma1 + kMaxAdaptOffsetMs:
            self.last_update_threshold_ms = now_ms
            return
        if abs(modified_trend) < self.gamma1:
            k = k_down_
        else:
            k = k_up_
        kMaxTimeDeltaMs = 100
        time_delta_ms = min(now_ms - self.last_update_threshold_ms, kMaxTimeDeltaMs)
        self.gamma1 += k * (abs(modified_trend) - self.gamma1) * time_delta_ms
        if self.gamma1 < 6:
            self.gamma1 = 6
        elif self.gamma1 > 600:
            self.gamma1 = 600
        self.last_update_threshold_ms = now_ms

    def ChangeState(self):
        overuse_flag = self.overuse_flag
        if overuse_flag == "NORMAL":
            if self.state == "Hold":
                self.state = "Increase"
        elif overuse_flag == "OVERUSE":
            if self.state != "Decrease":
                self.state = "Decrease"
        elif overuse_flag == "UNDERUSE":
            self.state = "Hold"
        return self.state

    def rate_adaptation_by_delay(self, state):
        """
        Determine the delay-based bandwidth estimation.
        """
        estimated_throughput = sum(pkt.size for pkt in self.packets_list)
        if len(self.packets_list) == 0:
            estimated_throughput_bps = 0.0
        else:
            time_delta = self.now_ms - self.packets_list[0].receive_timestamp
            time_delta = max(time_delta, Time_Interval)
            estimated_throughput_bps = 1000 * 8 * estimated_throughput / time_delta
        estimated_throughput_kbps = estimated_throughput_bps / 1000

        throughput_based_limit = 1.5 * estimated_throughput_bps + 10_000
        std_max_bit_rate = (
            pow(self.var_max_bitrate_kbps_ * self.avg_max_bitrate_kbps_, 0.5)
            if self.avg_max_bitrate_kbps_ >= 0
            else 0.0
        )

        if state == "Increase":
            if (
                self.avg_max_bitrate_kbps_ >= 0
                and estimated_throughput_kbps
                > self.avg_max_bitrate_kbps_ + 3 * std_max_bit_rate
            ):
                self.avg_max_bitrate_kbps_ = -1.0
                self.rate_control_region_ = "kRcMaxUnknown"

            if self.rate_control_region_ == "kRcNearMax":
                additive_increase_bps = self.AdditiveRateIncrease(
                    self.now_ms, self.time_last_bitrate_change_
                )
                bandwidth_estimation = (
                    self.last_bandwidth_estimation + additive_increase_bps
                )
            elif self.rate_control_region_ == "kRcMaxUnknown":
                multiplicative_increase_bps = self.MultiplicativeRateIncrease(
                    self.now_ms, self.time_last_bitrate_change_
                )
                bandwidth_estimation = (
                    self.last_bandwidth_estimation + multiplicative_increase_bps
                )
            else:
                bandwidth_estimation = self.last_bandwidth_estimation
            bandwidth_estimation = min(bandwidth_estimation, throughput_based_limit)
            self.time_last_bitrate_change_ = self.now_ms
        elif state == "Decrease":
            beta = alpha
            bandwidth_estimation = beta * estimated_throughput_bps + 0.5
            if bandwidth_estimation > self.last_bandwidth_estimation:
                if (
                    self.rate_control_region_ != "kRcMaxUnknown"
                    and self.avg_max_bitrate_kbps_ >= 0
                ):
                    bandwidth_estimation = (
                        beta * self.avg_max_bitrate_kbps_ * 1000 + 0.5
                    )
                bandwidth_estimation = min(
                    bandwidth_estimation, self.last_bandwidth_estimation
                )
            self.rate_control_region_ = "kRcNearMax"

            if (
                self.avg_max_bitrate_kbps_ >= 0
                and estimated_throughput_kbps
                < self.avg_max_bitrate_kbps_ - 3 * std_max_bit_rate
            ):
                self.avg_max_bitrate_kbps_ = -1.0
            self.UpdateMaxThroughputEstimate(estimated_throughput_kbps)

            self.state = "Hold"
            self.time_last_bitrate_change_ = self.now_ms
        elif state == "Hold":
            bandwidth_estimation = self.last_bandwidth_estimation
        else:
            bandwidth_estimation = self.last_bandwidth_estimation
        return bandwidth_estimation

    def AdditiveRateIncrease(self, now_ms, last_ms):
        """
        Implementation of additive rate growth algorithm.
        """
        sum_packet_size = sum(pkt.size for pkt in self.packets_list)
        avg_packet_size = 8 * sum_packet_size / len(self.packets_list)

        beta = 0.0
        response_time = 120

        if last_ms > 0:
            beta = min((now_ms - last_ms) / response_time, 1.0)
        return max(800, beta * avg_packet_size)

    def MultiplicativeRateIncrease(self, now_ms, last_ms):
        """
        Implementation of multiplicative rate growth algorithm.
        """
        growth = eta
        if last_ms > -1:
            time_since_last_update_ms = min(now_ms - last_ms, 1000)
            growth = pow(growth, time_since_last_update_ms / 1000)
        return max(self.last_bandwidth_estimation * (growth - 1.0), 1000.0)

    def UpdateMaxThroughputEstimate(self, estimated_throughput_kbps):
        """
        Update estimates of the maximum throughput at overuse.
        """
        ewma_alpha = 0.05
        if self.avg_max_bitrate_kbps_ == -1:
            self.avg_max_bitrate_kbps_ = estimated_throughput_kbps
        else:
            self.avg_max_bitrate_kbps_ = (
                1 - ewma_alpha
            ) * self.avg_max_bitrate_kbps_ + ewma_alpha * estimated_throughput_kbps
        norm = max(self.avg_max_bitrate_kbps_, 1.0)
        var_value = (
            pow((self.avg_max_bitrate_kbps_ - estimated_throughput_kbps), 2) / norm
        )
        self.var_max_bitrate_kbps_ = (
            1 - ewma_alpha
        ) * self.var_max_bitrate_kbps_ + ewma_alpha * var_value
        self.var_max_bitrate_kbps_ = max(0.4, min(2.5, self.var_max_bitrate_kbps_))


class PacketInfo:
    def __init__(self):
        self.payload_type = None
        self.sequence_number = None  # int
        self.send_timestamp = None  # int, ms
        self.ssrc = None  # int
        self.padding_length = None  # int, B
        self.header_length = None  # int, B
        self.receive_timestamp = None  # int, ms
        self.payload_size = None  # int, B
        self.bandwidth_prediction = None  # int, bps
        self.size = None


class PacketGroup:
    def __init__(self, pkt_group):
        self.pkts = pkt_group
        self.arrival_time_list = [pkt.receive_timestamp for pkt in pkt_group]
        self.send_time_list = [pkt.send_timestamp for pkt in pkt_group]
        self.pkt_group_size = sum(pkt.size for pkt in pkt_group)
        self.pkt_num_in_group = len(pkt_group)
        self.complete_time = self.arrival_time_list[-1]
        self.transfer_duration = self.arrival_time_list[-1] - self.arrival_time_list[0]
