function platform_build_bootimg(){
	local KERNEL="${OUTDIR}/uefi-${DEVICE}-kernel"
	if [ ! -f "${KERNEL}" ]
	then
		KERNEL="${WORKSPACE}/uefi-${DEVICE}-kernel"
	fi
	local ESP="${OUTDIR}/hawaii-esp.img"
	local ESP_ARG=()
	if ! "${QEMU_SEMIHOST}"
	then
		local ESP_PAYLOAD_ARG=()
		if [ -n "${HAWAII_ESP_PAYLOAD_DIR:-}" ]
		then
			ESP_PAYLOAD_ARG=(--payload-dir "${HAWAII_ESP_PAYLOAD_DIR}")
		fi
		python3 "${ROOTDIR}/tools/build_hawaii_hw_esp.py" --out "${ESP}" \
			"${ESP_PAYLOAD_ARG[@]}" ||return "$?"
		ESP_ARG=(--esp "${ESP}")
	fi
	python3 "${ROOTDIR}/tools/pack_hawaii_bootimg.py" \
		--device "${DEVICE}" \
		--outdir "${OUTDIR}" \
		--kernel "${KERNEL}" \
		"${ESP_ARG[@]}" \
		||return "$?"
}
