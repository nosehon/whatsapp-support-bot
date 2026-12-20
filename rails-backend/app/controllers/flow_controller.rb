class FlowController < ActionController::API
  def create
    return head :not_found unless ENV["BOT_MODE"] == "n8n_ollama"
    token = ENV["FLOW_TOKEN"].to_s
    return head :unauthorized unless token.present? && ActiveSupport::SecurityUtils.secure_compare(request.headers["X-Flow-Token"].to_s, token)

    if params[:step] == "next"
      message = Message.where(direction: "inbound", processing_status: "pending").order(:id).first
      return render json: { pending: false } unless message
      settings = BotSetting.current
      needs_ai = settings.bot_enabled && settings.ai_enabled && message.conversation.status == "bot" &&
        !Answers::Responder.local_answer(message, settings)
      return render json: { pending: true, id: message.id, needs_ai: needs_ai,
        query: { request_id: message.id.to_s, question: message.body.first(3000),
          history: Answers::Responder.recent_history(message.conversation, message) } }
    elsif params[:step] == "process"
      id = params.require(:id)
      answer = params[:answer]&.permit(:status, :answer, sources: [:source, :page])&.to_h
      ProcessInboundMessageJob.perform_now(id, external: true, answer: answer)
    else
      id = Message.where(direction: "outbound", delivery_status: "queued").minimum(:id)
      DeliverMessageJob.perform_now(id) if id
    end
    render json: { processed: id.present? }
  end
end
