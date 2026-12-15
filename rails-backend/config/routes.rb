Rails.application.routes.draw do
  # Define your application routes per the DSL in https://guides.rubyonrails.org/routing.html

  get "up", to: "health#show"
  namespace :api do
    namespace :v1 do
      post "waha/webhook", to: "waha_webhooks#create"
    end
  end

  # Defines the root path route ("/")
  # root "posts#index"
end
